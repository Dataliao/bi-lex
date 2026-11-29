"""落地校验：挖掘产出进库前的唯一一道自动闸。

模型会编东西 —— 编字段、编口径、把"描述"写成"指令"。这里三道闸，任一不过就丢弃该条，
**并且记下丢弃原因**（原因会随批次返回给审核员：知道模型怎么想错，比只看到"挖出 3 条"有用）。

1. 字段真实存在：`table.column` 必须在最新画像里。防"凭空造字段"——
   这类知识进了库不会报错，只会在召回时把模型引到一个不存在的列上。
2. 口径里不许有 SQL 片段：`WHERE status <> 4` 这种进了 `usage_rule`，
   下次生成会被原样拼进 Prompt，而 Prompt 的规则区是自然语言区。
3. 描述不得渗进口径（C1）：字段说明被当成查询过滤条件，是旧系统净 −5 题的那个坑。
   做法是"描述里的整句如果出现在口径里，就判这条口径不可信"。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

# SQL 关键字/符号出现在一句"给人看的口径"里，说明模型在抄 SQL
_SQL_SMELL = re.compile(
    r"\b(select|from|where|join|left|right|inner|group\s+by|order\s+by|having|limit|"
    r"union|insert|update|delete|drop|alter|case\s+when|coalesce|distinct)\b"
    r"|[=<>]|!=|\bcount\s*\(|\bsum\s*\(",
    re.IGNORECASE,
)

# 单条文本的长度上下限：太短没有信息量（"金额"），太长基本是模型在写散文
MIN_TEXT = 4
MAX_DESC = 200
MAX_RULE = 160
MIN_ALIAS = 2
MAX_ALIAS = 20


@dataclass
class Candidate:
    """一条校验通过的候选知识（尚未落库、尚未关联到具体条目）。"""

    kind: str                      # term | synonym | rule
    target: str                    # table.column 或表名
    table: str
    column: str | None
    business_name: str | None = None
    biz_desc: str | None = None
    usage_rule: str | None = None
    alias: str | None = None
    reason: str | None = None
    evidence: str | None = None
    confidence: float = 0.5

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "target": self.target,
            "table": self.table,
            "column": self.column,
            "business_name": self.business_name,
            "biz_desc": self.biz_desc,
            "usage_rule": self.usage_rule,
            "alias": self.alias,
            "reason": self.reason,
            "evidence": self.evidence,
            "confidence": round(float(self.confidence), 3),
        }


@dataclass
class ValidationResult:
    accepted: list[Candidate] = field(default_factory=list)
    dropped: list[dict[str, str]] = field(default_factory=list)

    def drop(self, raw: Any, reason: str) -> None:
        self.dropped.append({"raw": str(raw)[:200], "reason": reason})


def _text(value: Any) -> str:
    return str(value or "").strip()


def _confidence(value: Any) -> float:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return 0.5
    return min(max(num, 0.0), 1.0)


def _split_target(raw: Any, tables: list[str]) -> tuple[str, str | None] | None:
    """把 `orders.total_amount` / `total_amount` 归一成 (表, 列)。

    只给列名时，如果这条 SQL 里恰好只有一张表有这个列，就认它 —— 否则判歧义丢弃。
    猜表是危险的：`name` 这种列在五张表里都有，猜错等于给模型一条错误的路。
    """
    text = _text(raw).lower()
    if not text:
        return None
    if "." in text:
        table, column = text.split(".", 1)
        return (table.strip(), column.strip()) if table and column else None
    return ("", text)


def _resolve(
    target: tuple[str, str | None], known: dict[str, set[str]]
) -> tuple[str, str] | None:
    table, column = target
    if table and column:
        return (table, column) if column in known.get(table, set()) else None
    if column:  # 只给了列名
        hits = [t for t, cols in known.items() if column in cols]
        return (hits[0], column) if len(hits) == 1 else None
    return None


def apply(
    payload: dict[str, Any],
    known: dict[str, set[str]],
) -> ValidationResult:
    """把模型返回的 JSON 过闸，产出候选列表。

    `known` = {表名: {列名...}}，来自最新画像快照（见 `schema_digest.digest`）。
    """
    result = ValidationResult()

    for raw in payload.get("terms") or []:
        if not isinstance(raw, dict):
            result.drop(raw, "格式不是对象")
            continue
        resolved = _resolve(_split_target(raw.get("name"), list(known)) or ("", None), known)
        if resolved is None:
            result.drop(raw, "字段在画像里不存在，或列名在多个表里出现（歧义）")
            continue
        table, column = resolved
        desc = _text(raw.get("biz_desc")) or None
        if desc and not (MIN_TEXT <= len(desc) <= MAX_DESC):
            result.drop(raw, f"描述长度不合规（{len(desc)} 字）")
            continue
        result.accepted.append(
            Candidate(
                kind="term",
                target=f"{table}.{column}",
                table=table,
                column=column,
                business_name=_text(raw.get("business_name")) or None,
                biz_desc=desc,
                evidence=_text(raw.get("evidence")) or None,
                confidence=_confidence(raw.get("confidence")),
            )
        )

    for raw in payload.get("synonyms") or []:
        if not isinstance(raw, dict):
            result.drop(raw, "格式不是对象")
            continue
        resolved = _resolve(_split_target(raw.get("term"), list(known)) or ("", None), known)
        if resolved is None:
            result.drop(raw, "同义词指向的字段不存在")
            continue
        table, column = resolved
        alias = _text(raw.get("alias"))
        if not (MIN_ALIAS <= len(alias) <= MAX_ALIAS):
            result.drop(raw, f"别名长度不合规（{len(alias)} 字）")
            continue
        if alias.lower() in {column.lower(), f"{table}.{column}".lower()}:
            result.drop(raw, "别名与列名相同，没有增量")
            continue
        result.accepted.append(
            Candidate(
                kind="synonym",
                target=f"{table}.{column}",
                table=table,
                column=column,
                alias=alias,
                reason=_text(raw.get("reason")) or None,
                confidence=_confidence(raw.get("confidence")),
            )
        )

    for raw in payload.get("rules") or []:
        if not isinstance(raw, dict):
            result.drop(raw, "格式不是对象")
            continue
        resolved = _resolve(_split_target(raw.get("target"), list(known)) or ("", None), known)
        if resolved is None:
            result.drop(raw, "口径指向的字段不存在")
            continue
        table, column = resolved
        rule = _text(raw.get("usage_rule"))
        if not (MIN_TEXT <= len(rule) <= MAX_RULE):
            result.drop(raw, f"口径长度不合规（{len(rule)} 字）")
            continue
        # 闸 2：口径区是自然语言区，不允许混进 SQL 片段
        if _SQL_SMELL.search(rule):
            result.drop(raw, "口径里含 SQL 关键字或符号（会被原样拼进 Prompt 的规则区）")
            continue
        result.accepted.append(
            Candidate(
                kind="rule",
                target=f"{table}.{column}",
                table=table,
                column=column,
                usage_rule=rule,
                evidence=_text(raw.get("evidence")) or None,
                confidence=_confidence(raw.get("confidence")),
            )
        )

    # 闸 3（C1）：同一条目的"描述"整句出现在"口径"里，说明模型把说明当成了指令
    desc_by_target = {c.target: c.biz_desc for c in result.accepted if c.kind == "term" and c.biz_desc}
    kept: list[Candidate] = []
    for cand in result.accepted:
        if cand.kind == "rule":
            desc = desc_by_target.get(cand.target)
            if desc and len(desc) >= 8 and desc in (cand.usage_rule or ""):
                result.drop({"target": cand.target, "usage_rule": cand.usage_rule}, "描述被当成口径（C1）")
                continue
        kept.append(cand)
    result.accepted = kept

    if not result.accepted and not result.dropped:
        # 空产出是合法结果，不算错；这条分支只为了给调用方一个可读的说明
        result.drop({"note": "模型没有产出任何知识"}, "空产出")

    return result
