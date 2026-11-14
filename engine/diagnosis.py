"""单题链路诊断：把一次生成的每一环摊成**结构化数据**（S11）。

与 `tools/diagnose_chain.py` 的分工：

- 本模块产出 **dict**，供 HTTP 接口与前端渲染
- 命令行工具产出 **markdown 报告**，供人直接读

两者共用本模块的探针函数。上一版把这份逻辑写在 CLI 里，页面要复用就只能
再抄一遍 —— 那正是"同一逻辑两份拷贝、改一处漏一处"的经典失败模式。

测试台只回答一件事：**这条链每一环给了模型什么、模型又还回来什么**。
所以这里不再有题库、金标准与准确率判定 —— 那些是回归流水线的活，混进来只会
让"跑通没有"这个问题被准确率数字盖住。

`diagnose()` 会**真实调用一次模型**（也就是 answer()），耗时与花费按一次问答算。
"""

from __future__ import annotations

from collections import Counter
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

import sqlglot
from sqlglot import exp

from config.settings import settings
from engine import guard
from engine.context import DictionaryContext, render_schema, retrieve
from engine.generate import SYSTEM_PROMPT
from engine.normalize import extract_time_range, question_hash, unit_hints
from engine.pipeline import answer as run_answer
from engine.recall import recall
from lexicon.store import SnapshotBundle, load_snapshot
from profile.service import get_schema
from telemetry.logger import get_logger

log = get_logger(__name__)


# --------------------------------------------------------------------------
# SQL 解析探针
# --------------------------------------------------------------------------
def tables_in(sql: str) -> set[str]:
    try:
        tree = sqlglot.parse_one(sql, read="mysql")
    except Exception:  # noqa: BLE001
        return set()
    return {t.name for t in tree.find_all(exp.Table) if t.name}


def columns_in(sql: str) -> set[tuple[str, str]]:
    """(真实表名, 列)。

    🔴 必须先把 `o.order_status` 里的别名 `o` 映射回 `orders`：金标准 SQL 一律带别名，
    直接拿 `col.table` 当表名会让"知识送达率"恒为 0 —— 这个假 0 比真 0 更有害。
    """
    try:
        tree = sqlglot.parse_one(sql, read="mysql")
    except Exception:  # noqa: BLE001
        return set()
    alias_map: dict[str, str] = {}
    for t in tree.find_all(exp.Table):
        if t.name:
            alias_map[t.alias_or_name] = t.name
            alias_map[t.name] = t.name
    tables = {t.name for t in tree.find_all(exp.Table) if t.name}
    only = next(iter(tables)) if len(tables) == 1 else "?"
    out: set[tuple[str, str]] = set()
    for col in tree.find_all(exp.Column):
        real = alias_map.get(col.table, col.table or only)
        out.add((real, col.name))
    return out


def _num(value: Any) -> Decimal | None:
    """把 "45.04%"、"-1,234.00" 这类展示格式归一成数值。归一不了返回 None。"""
    if isinstance(value, (int, float, Decimal)):
        return Decimal(str(value)).normalize()
    text = str(value).strip().replace(",", "").replace("，", "").rstrip("%").strip()
    if not text:
        return None
    try:
        return Decimal(text).normalize()
    except InvalidOperation:
        return None


def loose_equal(a: list[list[Any]], b: list[list[Any]]) -> bool:
    """逐格数值等价（不比较展示格式）。用来识别"模型对了、只是带了 %"。"""

    def norm(rows: list[list[Any]]) -> Counter:
        out: Counter = Counter()
        for row in rows:
            out[tuple(f"n:{_num(v)}" if _num(v) is not None else f"s:{str(v).strip()}" for v in row)] += 1
        return out

    return norm(a) == norm(b)


def select_names(sql: str) -> list[str]:
    """SELECT 列表的列名/别名。

    只比输出列，不比 WHERE/JOIN 里出现的所有列 —— 后者会把 `orders.item_count`
    这类**设计认可的等价冗余列**误报成"缺失 order_items.quantity"，
    让一次正确的查询看起来像错的。列名不同也不等于错，判定看的是结果集。
    """
    try:
        tree = sqlglot.parse_one(sql, read="mysql")
    except Exception:  # noqa: BLE001
        return []
    names: list[str] = []
    for item in tree.find_all(exp.Select):
        for projection in item.expressions:
            names.append(projection.alias_or_name or "?")
        break
    return names


def key_columns(schema: dict[str, Any]) -> set[tuple[str, str]]:
    """主键 + 关系两端。这些列的知识就是"用来 JOIN"，不该算进知识送达率。"""
    out: set[tuple[str, str]] = set()
    for table in schema.get("tables", []):
        for col in table.get("primary_key") or []:
            out.add((table["name"], col))
    for rel in schema.get("relations", []):
        out.add((rel["child_table"], rel["child_column"]))
        out.add((rel["parent_table"], rel["parent_column"]))
    return out


# --------------------------------------------------------------------------
# 诊断主体
# --------------------------------------------------------------------------
def diagnose(
    question: str,
    *,
    bundle: SnapshotBundle | None = None,
    schema: dict[str, Any] | None = None,
    allowed: set[str] | None = None,
    use_vector: bool = True,
) -> dict[str, Any]:
    """跑一次完整链路并摊开每一环。

    返回的都是**这一轮真实发生的事**：召回命中了什么、真正拼进 Prompt 的分块、
    守卫结论、执行结果。不预测、不补零 —— 拿不到就留空，让页面显示"无"。
    这也是它跟回归评测的分工：这里回答"链路通不通、注入了什么"，不回答"准不准"。
    """
    bundle = bundle if bundle is not None else load_snapshot()
    schema = schema if schema is not None else get_schema()
    allowed = allowed if allowed is not None else guard.allowed_tables(schema)

    flags: list[str] = []
    out: dict[str, Any] = {
        "question": question,
        "snapshot_id": bundle.snapshot_id if bundle else None,
        "flags": flags,
    }

    # ---------- 1. 归一化 ----------
    tr = extract_time_range(question, date.today())
    out["normalize"] = {
        "hash": question_hash(question)[:16],
        "time_range": {"label": tr.label, "readable": tr.readable()} if tr else None,
        "unit_hints": unit_hints(question),
    }

    # ---------- 2. 召回 ----------
    recalled = recall(question, bundle, use_vector=use_vector)
    ctx: DictionaryContext = retrieve(question, bundle, use_vector=use_vector)
    out["recall"] = {
        "vector_used": recalled.vector_used,
        "vector_note": recalled.vector_note or "",
        "hit_count": len(recalled.hits),
        "counts": {
            "terms": len(ctx.terms),
            "values": len(ctx.values),
            "relations": len(ctx.relations),
        },
        "hits": [
            {
                "entity_id": h.entity_id,
                "score": round(h.score, 3),
                "source": h.source,
                "name": h.name,
                "entity_type": h.entity_type,
                "table": h.item.get("table"),
                "column": h.item.get("column"),
                "business_name": h.item.get("business_name"),
            }
            for h in recalled.hits[:40]
        ],
        # ⚠️ `ctx.candidates` 是 dict 列表（`DictionaryContext` 已做过取值噪声裁剪），
        # 不是 `Candidate` 对象 —— 这里必须用下标，不能用属性。
        "candidates": [
            {
                "table": c.get("table"),
                "column": c.get("column"),
                "value": c.get("value"),
                "similarity": c.get("similarity"),
                "freq": c.get("freq"),
            }
            for c in ctx.candidates[:20]
        ],
    }
    if not recalled.hits:
        flags.append("未召回任何词条（结构块兜底整库注入）")

    # ---------- 3. 真实链路 ----------
    # 标 channel='eval'：测试台发起的查询要和外部调用方（'api'）分开，
    # 否则"最近运行"里分不清"有人在用"还是"我在调试"。
    ans = run_answer(question, bundle=bundle, channel="eval")
    out["answer"] = ans.to_dict()
    if ans.path == "deterministic":
        flags.append("命中确定性 SQL（未调用模型）")

    # ---------- 4. Prompt：以**真实发送**的分块为准 ----------
    # 修复重试时最后一轮会多带"上一轮的错误反馈"，所以不能在这里重新拼一遍。
    blocks = ans.prompt_blocks
    out["prompt"] = {
        "total_chars": ans.prompt_chars,
        "system_chars": len(SYSTEM_PROMPT),
        # 系统规则是固定文本，但"固定"不等于"不用看"：确认它没被改胖，是链路体检的一环。
        "system_text": SYSTEM_PROMPT,
        "blocks": [
            {"label": b["label"], "chars": len(b["content"]), "content": b["content"]}
            for b in blocks
        ],
    }

    # ---------- 5. Schema 注入 ----------
    schema_text = next((b["content"] for b in blocks if b["label"] == "可用表结构"), "")
    all_tables = [t["name"] for t in schema["tables"]]
    injected = [t for t in all_tables if t in schema_text]
    out["schema_block"] = {
        "full_chars": len(render_schema(schema, None)),
        "injected_chars": len(schema_text),
        "prune_min_chars": settings.schema_prune_min_chars,
        "pruned": len(injected) < len(all_tables),
        "injected_tables": injected,
        "dropped_tables": [t for t in all_tables if t not in injected],
        "total_tables": len(all_tables),
    }

    # ---------- 6. 口径污染 ----------
    knowledge_text = "\n".join(b["content"] for b in blocks if b["label"] != "可用表结构")
    polluted = [w for w in ("仅统计", "只统计", "不含", "口径") if w in knowledge_text]
    out["pollution"] = {"hit": bool(polluted), "words": polluted}
    if polluted:
        flags.append(f"口径污染 {polluted}")

    # ---------- 7. 守卫 ----------
    checked = guard.check(ans.sql, allowed)
    out["guard"] = {"ok": checked.ok, "error": checked.error}
    if not checked.ok:
        flags.append(f"守卫拦截 {checked.error}")

    log.info(
        "诊断完成：召回={} 注入表={}/{} token={}+{} 耗时={}ms",
        len(recalled.hits), len(injected), len(all_tables),
        ans.token_in, ans.token_out, ans.latency_ms,
    )
    return out
