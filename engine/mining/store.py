"""把候选落成 draft 变更集 —— **不写 `lex_entry`**。

为什么不在这一步就写 `lex_entry(status='candidate')`：预写会带来两个麻烦，
而且都有更简单的替代：

1. 驳回之后要清残留。"这条是不是刚才被拒的那条"只能靠时间戳猜；
2. "正在审核"与"已经生效"在库里长得一样，任何一次误查都会把它们混起来。

所以审核看的是 `payload.changes`，只有 `approve` 那一刻才写条目。
代价是审核页拿不到"候选实体的 id"—— 也不需要，它改的是 `(entity_type, name)`。

**两条降噪规则**（跑真实模型之后才加的，都是被实际输出逼出来的）：

1. 与现值**完全相同**的改动直接丢掉（精确比对，不做相似度）。
   曾经想用字符相似度（`difflib`）过滤"改了个说法"的噪音，实测否决：
   「统计营收时排除已退款订单」与「统计营收时排除未支付订单」相似度正好 0.75 ——
   字面几乎一样、语义相反。任何按相似度设的阈值，都会在某一对真正相反的口径上失效。
   宁可让审核页多几行（反正默认未采纳），也不能自作主张扔掉一条该看的改动。
2. **覆盖已有内容的改动默认不采纳**（`needs_review=True`）。实测那次挖掘把一条
   人写的口径「统计渠道销量时用下单渠道，不要用客户注册渠道」改成了
   「按渠道分组并对订单计数」—— 后者更弱，一键通过就等于把好知识换了。
   所以默认只补空缺（`before` 为空），要改已有的必须审核员逐条勾选。

`before` 值是**写入时**快照的：审核员看到的是"提交挖掘那一刻库里是什么"。
如果这中间别人又改过，`approve` 会再对一次并拒绝覆盖（见 `lexicon/changeset.py`）。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select

from db.models import Alias, Changeset, Entry
from db.session import system_session
from engine.mining.agent import MineOutcome
from engine.mining.validate import Candidate
from telemetry.logger import get_logger

log = get_logger(__name__)

def _lookup(session: Any, name: str) -> Entry | None:
    return session.execute(
        select(Entry).filter_by(entity_type="term", name=name, scope="shared")
    ).scalar_one_or_none()


def _change(cand: Candidate, entry: Entry | None, alias_exists: bool) -> dict[str, Any] | None:
    """把候选翻成一条改动。返回 None 表示"改了也等于没改"，不必进审核队列。"""
    base = {
        "entity_type": "term",
        "name": cand.target,
        "table": cand.table,
        "column": cand.column,
        "kind": cand.kind,
        "reason": cand.reason or cand.evidence,
        "confidence": round(float(cand.confidence), 3),
        "accepted": True,
    }

    if cand.kind == "synonym":
        if entry is None or alias_exists:
            # 条目还不存在时先建条目、别名随条目走 —— 交给 create_entry 那条分支，
            # 这里直接跳过，避免"先有别名后有条目"的半截状态。
            return None
        return {
            **base,
            "op": "add_alias",
            "alias": cand.alias,
            "alias_type": "term",
            "before": None,
            "after": cand.alias,
        }

    if cand.kind == "term":
        if entry is None:
            return {**base, "op": "create_entry", "before": None, "after": cand.biz_desc,
                    "business_name": cand.business_name}
        before = entry.biz_desc or ""
        if not cand.biz_desc or cand.biz_desc == before:
            return None
        return {**base, "op": "update_desc", "before": before, "after": cand.biz_desc,
                "business_name": cand.business_name,
                # 覆盖已有描述 = 替人做决定，默认不采纳
                "accepted": not before, "needs_review": bool(before)}

    # rule
    if entry is None:
        return {**base, "op": "create_entry", "before": None, "after": cand.usage_rule}
    before = entry.usage_rule or ""
    if not cand.usage_rule or cand.usage_rule == before:
        return None
    return {**base, "op": "set_rule", "before": before, "after": cand.usage_rule,
            "accepted": not before, "needs_review": bool(before)}


def _field_key(change: dict[str, Any]) -> str:
    """同一条目的同一个字段只允许一条改动。

    模型经常就同一个字段产出两条口径（"按渠道分组计数" 与 "不按状态过滤"），
    两条都应用的话，先后顺序决定最终值 —— 那等于把"谁最后写"当成决策，
    而审核员看到的是一屏两行，根本不会意识到它们在抢同一个位置。
    """
    op = change.get("op")
    if op == "add_alias":
        return f"{change.get('name')}#alias:{change.get('alias')}"
    return f"{change.get('name')}#{op}"


def _dedupe(changes: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """同一个"条目 + 字段"只留置信度最高的一条，其余记原因丢弃。"""
    best: dict[str, dict[str, Any]] = {}
    dropped: list[dict[str, str]] = []
    for change in changes:
        key = _field_key(change)
        kept = best.get(key)
        if kept is None:
            best[key] = change
            continue
        loser = change if change.get("confidence", 0) <= kept.get("confidence", 0) else kept
        winner = kept if loser is change else change
        best[key] = winner
        dropped.append(
            {
                "raw": f"{loser.get('name')} → {(loser.get('after') or '')[:60]}",
                "reason": f"同一字段的重复改动，已保留置信度更高的一条（{winner.get('confidence')}）",
            }
        )
    return list(best.values()), dropped


def build_changes(outcome: MineOutcome) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """把候选翻成改动清单（带 `before` 值）。返回 (改动, 被去重掉的)。"""
    changes: list[dict[str, Any]] = []
    with system_session() as s:
        for cand in outcome.candidates:
            entry = _lookup(s, cand.target)
            alias_exists = False
            if entry is not None and cand.kind == "synonym":
                alias_exists = (
                    s.execute(
                        select(Alias.id).filter_by(
                            entry_id=entry.id, alias=cand.alias, alias_type="term"
                        )
                    ).scalar_one_or_none()
                    is not None
                )
            change = _change(cand, entry, alias_exists)
            if change is not None:
                changes.append(change)
    return _dedupe(changes)


def persist_changeset(
    question: str, sql: str, outcome: MineOutcome, *, operator: str = "web"
) -> dict[str, Any]:
    """落成 draft 变更集。返回批次摘要（含 `changeset_id` 与逐条改动）。"""
    changes, deduped = build_changes(outcome)
    source = {
        "question": question,
        "sql": sql,
        "model": outcome.model,
        "tables": outcome.tables,
        "mined_at": datetime.now().isoformat(timespec="seconds"),
        "mined_by": operator,
        "token_in": outcome.token_in,
        "token_out": outcome.token_out,
        "prompt_chars": outcome.prompt_chars,
    }
    payload = {
        "changes": changes,
        "source": source,
        "dropped": list(outcome.dropped) + deduped,
    }

    with system_session() as s:
        cs = Changeset(
            title=f"挖掘：{question[:40]}",
            origin="mined",
            status="draft",
            payload=payload,
        )
        s.add(cs)
        s.flush()
        changeset_id = int(cs.id)

    log.info(
        "挖掘落库：变更集 #{} 改动 {} 条（候选 {} 条；{} 条与现状相同或重复，已略过）",
        changeset_id, len(changes), len(outcome.candidates),
        len(outcome.candidates) - len(changes),
    )
    return {
        "changeset_id": changeset_id,
        "change_count": len(changes),
        "counts": outcome.counts,
        "changes": changes,
        "dropped": payload["dropped"],
        "source": source,
    }
