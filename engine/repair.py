"""修复：五类错误各有各的处理，**不能一视同仁地重试**。

| 错误 | 处理 | 理由 |
|---|---|---|
| 语法错 / 列不存在 / 表不存在 / 列歧义 / GROUP BY 违规 | 带着错误原文重试（上限 `max_repair_attempts`） | 模型看得懂"Unknown column 'x'"这类反馈，第二轮通常就改对 |
| 结果为空 | **白名单换值**（D7） | 十有八九是用户说法与库里取值不一致（"黑卡会员" vs "铂金会员"），重试只会再编一个值 |
| 超时 / 无权限 / 其他 | 降级为失败，不再重试 | 重试只会把 5 秒超时变成 15 秒，对用户毫无价值 |

两条硬约束：
1. **换值只能来自白名单**（该列的真实取值集合），绝不接受模型现编的新值；
2. **每个动作都写 `repair_log`**，包括"决定不修"——否则事后无法判断失败是"没修"还是"修坏了"。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import sqlglot
from sqlglot import exp

from config.settings import settings
from engine.context import DictionaryContext
from engine.execute import ExecResult
from lexicon.store import SnapshotBundle
from telemetry.logger import get_logger

log = get_logger(__name__)

DIALECT = "mysql"

RETRYABLE = {
    "syntax_error", "unknown_column", "unknown_table",
    "ambiguous_column", "group_by_error",
}
DEGRADE = {"timeout", "permission", "other"}

# 候选相似度下限：低于这个值宁可让用户澄清，也不要瞎换（换错比不换更糟）
SWAP_MIN_SIMILARITY = 0.5


@dataclass
class RepairDecision:
    action: str          # retry | value_swap | none | degrade
    should_retry: bool
    feedback: list[str] = field(default_factory=list)
    note: str = ""


def classify_action(error_type: str | None) -> str:
    if error_type is None:
        return "none"
    if error_type in RETRYABLE:
        return "retry"
    if error_type == "empty_result":
        return "value_swap"
    if error_type in DEGRADE:
        return "degrade"
    return "degrade"


def decide(
    question: str,
    sql: str,
    result: ExecResult,
    attempt: int,
    *,
    ctx: DictionaryContext | None = None,
) -> RepairDecision:
    if result.ok and result.error_type != "empty_result":
        return RepairDecision("none", False, [], "执行成功")

    action = classify_action(result.error_type)

    if action == "retry":
        if attempt >= settings.max_repair_attempts:
            return RepairDecision("degrade", False, [], f"重试已达上限 {settings.max_repair_attempts} 次")
        return RepairDecision(
            "retry", True,
            [
                f"上一轮 SQL 执行失败（{result.error_type}）：{(result.error_message or '').strip()[:300]}",
                "请修正后重新输出完整 SQL。不要改变查询意图，只修错误本身。",
            ],
            f"{result.error_type} → 带错误原文重试",
        )

    if action == "value_swap":
        has_candidate = bool(ctx and ctx.candidates)
        if not has_candidate:
            return RepairDecision("none", False, [], "结果为空且无候选取值，按真实空结果返回")
        return RepairDecision("value_swap", False, [], "结果为空，尝试按白名单换值")

    return RepairDecision("degrade", False, [], f"{result.error_type} 不重试，直接降级")


# --------------------------------------------------------------------------
# 白名单换值
# --------------------------------------------------------------------------
@dataclass
class SwapChange:
    table: str
    column: str
    before: str
    after: str
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "table": self.table, "column": self.column, "before": self.before,
            "after": self.after, "reason": self.reason,
        }


@dataclass
class SwapResult:
    sql: str
    changes: list[SwapChange] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        return bool(self.changes)


def value_whitelist(bundle: SnapshotBundle | None) -> dict[tuple[str, str], dict[str, str]]:
    """(表, 列) → {别名/取值: 规范取值}。

    别名也收进来，是因为用户常说的是别名：`江浙沪` 是 `华东` 的合法说法，
    换值要落在**规范取值**上，而不是把别名直接塞进 SQL（库里存的是"华东"）。
    """
    table: dict[tuple[str, str], dict[str, str]] = {}
    if bundle is None:
        return table
    for item in bundle.values:
        meta = item.get("meta") or {}
        value = meta.get("value")
        t, c = item.get("table"), item.get("column")
        if not (value and t and c):
            continue
        mapping = table.setdefault((t, c), {})
        mapping[str(value)] = str(value)
        for alias in item.get("aliases") or []:
            mapping[str(alias)] = str(value)
    return table


def _alias_map(tree: exp.Expression) -> dict[str, str]:
    """`FROM addresses a` → {'a': 'addresses'}。不解析别名的话，带了别名的 SQL 全都换不了值。"""
    mapping: dict[str, str] = {}
    for table in tree.find_all(exp.Table):
        if not table.name:
            continue
        alias = table.alias
        mapping[alias or table.name] = table.name
    return mapping


def _literal_columns(tree: exp.Expression) -> dict[int, tuple[str, str]]:
    """字符串字面量 → 它被比较的那一列。只认安全、无歧义的四种上下文。"""
    aliases = _alias_map(tree)
    mapping: dict[int, tuple[str, str]] = {}
    for node in tree.find_all(exp.Literal):
        if not node.is_string:
            continue
        parent = node.parent
        column: exp.Column | None = None
        if isinstance(parent, (exp.EQ, exp.NEQ)):
            other = parent.expression if parent.this is node else parent.this
            if isinstance(other, exp.Column):
                column = other
        elif isinstance(parent, (exp.In, exp.Like)):
            target = parent.this
            if isinstance(target, exp.Column):
                column = target
        if column is not None and column.table:
            real = aliases.get(column.table, column.table)
            mapping[id(node)] = (real, column.name)
    return mapping


def swap_values(
    sql: str,
    *,
    bundle: SnapshotBundle | None,
    ctx: DictionaryContext | None,
    schema: dict[str, Any] | None = None,
) -> SwapResult:
    """把 SQL 里"库里根本没有"的取值换成白名单里的规范值。

    判定顺序：**别名优先**（用户说的就是别名，语义最确定），其次用召回给出的候选值。
    两种来源都必须落在该列的白名单里 —— 这一条是 D7 的全部意义。
    """
    whitelist = value_whitelist(bundle)
    if not whitelist or not sql:
        return SwapResult(sql)

    try:
        tree = sqlglot.parse_one(sql, read=DIALECT)
    except Exception as exc:  # noqa: BLE001 解析失败就不修，交给上层按语法错重试
        log.warning("换值放弃：SQL 无法解析 {}", exc)
        return SwapResult(sql)

    if schema:
        _fill_unqualified(tree, schema)

    columns = _literal_columns(tree)
    candidates: dict[tuple[str, str], list[tuple[float, str]]] = {}
    for cand in (ctx.candidates if ctx else []):
        candidates.setdefault((cand["table"], cand["column"]), []).append(
            (float(cand["similarity"]), str(cand["value"]))
        )

    changes: list[SwapChange] = []
    for node in list(tree.find_all(exp.Literal)):
        if not node.is_string:
            continue
        key = columns.get(id(node))
        if key is None:
            continue
        allowed = whitelist.get(key)
        if not allowed:
            continue
        current = node.this
        if current in allowed and allowed[current] == current:
            continue  # 已经是规范取值

        replacement = allowed.get(current)
        reason = "别名 → 规范取值"
        if replacement is None:
            best = max(
                ((sim, val) for sim, val in candidates.get(key, ()) if val in allowed.values()),
                default=None,
            )
            if best is None or best[0] < SWAP_MIN_SIMILARITY:
                continue
            replacement, reason = best[1], f"候选值（相似度 {best[0]:.2f}）→ 规范取值"

        if replacement == current:
            continue
        changes.append(
            SwapChange(key[0], key[1], current, replacement, reason)
        )
        node.replace(exp.Literal.string(replacement))

    if not changes:
        return SwapResult(sql)
    _dedupe_in_lists(tree)
    return SwapResult(tree.sql(dialect=DIALECT), changes)


def _dedupe_in_lists(tree: exp.Expression) -> None:
    """`IN ('华东', '华东')` → `IN ('华东')`。

    换值会把别名和规范值换成同一个，不该让这种重复留在 SQL 里 ——
    它不影响结果，但会让人读 SQL 时怀疑系统在乱改。
    """
    for node in tree.find_all(exp.In):
        literals = [e for e in node.expressions if isinstance(e, exp.Literal) and e.is_string]
        if len(literals) < 2:
            continue
        seen: set[str] = set()
        for lit in literals:
            if lit.this in seen:
                node.set(
                    "expressions",
                    [e for e in node.expressions if e is not lit],
                )
            else:
                seen.add(lit.this)


def _fill_unqualified(tree: exp.Expression, schema: dict[str, Any]) -> None:
    """给没写表名的列补上表名 —— 否则 `where region = '江浙沪'` 认不出是哪张表的列。

    只有在**全库唯一**时才补；有歧义就留空，宁可放弃换值也不猜表。
    """
    owner: dict[str, list[str]] = {}
    for t in schema.get("tables", []):
        for c in t.get("columns", []):
            owner.setdefault(c["name"], []).append(t["name"])

    single_from = [t.name for t in tree.find_all(exp.Table) if t.name]
    for column in tree.find_all(exp.Column):
        if column.table:
            continue
        tables = owner.get(column.name, [])
        if len(tables) == 1:
            column.set("table", exp.to_identifier(tables[0]))
        elif len(tables) > 1:
            scoped = [t for t in tables if t in single_from]
            if len(scoped) == 1:
                column.set("table", exp.to_identifier(scoped[0]))
