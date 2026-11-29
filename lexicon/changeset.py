"""变更集：待审 → 逐条采纳 → 上线（写条目 + 重建发布）。

三段职责，互相不能跳：

    draft  ──decide──▶  draft（记录哪些采纳、哪些驳回，**不上线**）
    draft  ──approve─▶  signed（写 lex_entry + 重建发布 + 切 is_current）

三条硬规矩：

1. **只有 `draft` 能签**。已签的再签一次会建两份一样的知识，而且第二次的
   `release_id` 会覆盖第一次 —— 看起来成功，实际丢了"这次上线对应哪份发布"。
2. **`before` 与库里现值不一致就不改这一条**。审核员看到的是提交挖掘那一刻的快照；
   如果这中间别人改过，静默覆盖等于替别人做了决定。冲突逐条报出来，不整批失败 ——
   十条改动里有一条冲突就全废，会让人放弃用这套流程。
3. **一条都没采纳就不许签**。空签会重建一份内容完全相同的发布，
   在发布历史里留下一条"什么都没改"的记录，之后没人能解释它是干什么的。

   注意"没采纳"现在**是常态而非异常**：挖掘侧把"覆盖已有内容"的改动默认设成未采纳
   （`engine/mining/store.py`），所以只补空缺的批次可以直接签，而要改已有知识时
   必须先在审核页逐条勾选。这个默认值是刻意的 —— 机器不该替人换掉已经审过的口径。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select

from db.models import Alias, Changeset, Entry
from db.session import system_session
from lexicon.store import add_alias, build_snapshot, upsert_entity
from telemetry.logger import get_logger

log = get_logger(__name__)

DRAFT = "draft"
SIGNED = "signed"
DISCARDED = "discarded"


class ChangesetError(RuntimeError):
    """审核动作不被允许（状态不符 / 下标越界 / 一条都没采纳）。路由层映射成 400。"""


class ChangesetNotFound(LookupError):
    """批次不存在。路由层映射成 404。"""


# --------------------------------------------------------------------------
# 读
# --------------------------------------------------------------------------
def _load(changeset_id: int) -> Changeset:
    with system_session() as s:
        cs = s.get(Changeset, changeset_id)
        if cs is None:
            raise ChangesetNotFound(f"变更集不存在：{changeset_id}")
        return cs


def _changes(cs: Changeset) -> list[dict[str, Any]]:
    return [dict(c) for c in ((cs.payload or {}).get("changes") or [])]


def _entry_state(session: Any, entity_type: str, name: str) -> dict[str, Any] | None:
    entry = session.execute(
        select(Entry).filter_by(entity_type=entity_type, name=name, scope="shared")
    ).scalar_one_or_none()
    if entry is None:
        return None
    return {
        "id": entry.id,
        "biz_desc": entry.biz_desc or "",
        "usage_rule": entry.usage_rule or "",
        "status": entry.status,
        "aliases": [a.alias for a in session.execute(
            select(Alias).filter_by(entry_id=entry.id)
        ).scalars()],
    }


def _enrich(changes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """给每条改动补上"库里现在是什么"，并标出是否已与 `before` 不一致。

    没有这一层，审核员看到的是"待把 orders.channel 的描述改成……"，
    不知道原来是什么，只能盲签。
    """
    with system_session() as s:
        for change in changes:
            current = _entry_state(s, change.get("entity_type", "term"), change.get("name", ""))
            change["current"] = current
            op = change.get("op")
            if op == "create_entry":
                change["conflict"] = current is not None
            elif op in ("update_desc", "set_rule"):
                field = "biz_desc" if op == "update_desc" else "usage_rule"
                live = (current or {}).get(field, "")
                change["conflict"] = live != (change.get("before") or "")
            elif op == "add_alias":
                aliases = (current or {}).get("aliases") or []
                change["conflict"] = change.get("alias") in aliases
            else:
                change["conflict"] = False
    return changes


def pending(limit: int = 50) -> list[dict[str, Any]]:
    """待审批次：`origin='mined'` 且仍是 draft。"""
    with system_session() as s:
        rows = s.execute(
            select(Changeset)
            .where(Changeset.status == DRAFT, Changeset.origin == "mined")
            .order_by(Changeset.id.desc())
            .limit(max(1, min(limit, 200)))
        ).scalars().all()
        out = []
        for cs in rows:
            changes = _changes(cs)
            source = (cs.payload or {}).get("source") or {}
            out.append(
                {
                    "changeset_id": cs.id,
                    "title": cs.title,
                    "status": cs.status,
                    "created_at": cs.created_at.isoformat() if cs.created_at else None,
                    "change_count": len(changes),
                    "accepted_count": sum(1 for c in changes if c.get("accepted", True)),
                    "question": source.get("question"),
                    "model": source.get("model"),
                    "tables": source.get("tables") or [],
                }
            )
    return out


def detail(changeset_id: int) -> dict[str, Any]:
    """单批次全貌：原始输入 + 逐条改动（含改前值）+ 审核记录。

    审核页必须能同时看到"问题 + 管理员给的 SQL"与"挖出来的知识"——
    判断"这条知识是否真能从那条 SQL 读出来"，只有并排看才可能。
    """
    cs = _load(changeset_id)
    payload = cs.payload or {}
    changes = _enrich(_changes(cs))
    return {
        "changeset_id": cs.id,
        "title": cs.title,
        "origin": cs.origin,
        "status": cs.status,
        "created_at": cs.created_at.isoformat() if cs.created_at else None,
        "reviewed_by": cs.reviewed_by,
        "reviewed_at": cs.reviewed_at.isoformat() if cs.reviewed_at else None,
        "signed_by": cs.signed_by,
        "signed_at": cs.signed_at.isoformat() if cs.signed_at else None,
        "release_id": cs.release_id,
        "note": cs.note,
        "source": payload.get("source") or {},
        "changes": changes,
        "dropped": payload.get("dropped") or [],
        "conflict_count": sum(1 for c in changes if c.get("conflict")),
    }


# --------------------------------------------------------------------------
# 审
# --------------------------------------------------------------------------
def decide(
    changeset_id: int,
    *,
    accepted: list[int] | None = None,
    rejected: list[int] | None = None,
    operator: str = "web",
    note: str | None = None,
) -> dict[str, Any]:
    """逐条采纳 / 驳回。只写结论，**不上线**。

    `accepted=None` 视为"没提交采纳名单"：把 `rejected` 里的置否，其余保持原状。
    这样前端可以只发"我拒了第 2、5 条"，不必每次重传全部下标。
    """
    with system_session() as s:
        cs = s.get(Changeset, changeset_id)
        if cs is None:
            raise ChangesetNotFound(f"变更集不存在：{changeset_id}")
        if cs.status != DRAFT:
            raise ChangesetError(f"只有 draft 能审核，当前状态是 {cs.status}")
        changes = _changes(cs)
        total = len(changes)
        for idx in (accepted or []) + (rejected or []):
            if not 0 <= int(idx) < total:
                raise ChangesetError(f"下标越界：{idx}（共 {total} 条改动）")
        if accepted:
            for idx in accepted:
                changes[int(idx)]["accepted"] = True
        for idx in rejected or []:
            changes[int(idx)]["accepted"] = False
        cs.payload = {**(cs.payload or {}), "changes": changes}
        cs.reviewed_by = operator
        cs.reviewed_at = datetime.now()
        if note:
            cs.note = note
        kept = sum(1 for c in changes if c.get("accepted", True))
        log.info("变更集 #{} 审核：采纳 {} / 驳回 {}（操作人 {}）",
                 changeset_id, kept, total - kept, operator)
    return {"changeset_id": changeset_id, "accepted": kept, "rejected": total - kept}


# --------------------------------------------------------------------------
# 上线
# --------------------------------------------------------------------------
def _apply_one(session: Any, change: dict[str, Any], operator: str) -> str | None:
    """应用一条改动。返回 `None` 表示成功，否则返回跳过原因（冲突）。"""
    op = change.get("op")
    entity_type = change.get("entity_type", "term")
    name = change.get("name", "")
    after = change.get("after")
    now = datetime.now()

    entry = session.execute(
        select(Entry).filter_by(entity_type=entity_type, name=name, scope="shared")
    ).scalar_one_or_none()

    if op == "create_entry":
        if entry is not None:
            return "条目已存在（挖掘后被创建过）"
        biz_desc = after if change.get("kind") == "term" else None
        usage_rule = after if change.get("kind") == "rule" else None
        entry, _ = upsert_entity(
            session,
            entity_type=entity_type,
            name=name,
            table_name=change.get("table"),
            column_name=change.get("column"),
            business_name=change.get("business_name"),
            biz_desc=biz_desc,
            usage_rule=usage_rule,
            source="mined",
            status="active",
        )
        entry.verified_at = now
        return None

    if entry is None:
        return "条目不存在（可能已被删除）"

    if op == "update_desc":
        if (entry.biz_desc or "") != (change.get("before") or ""):
            return "描述已被改动，拒绝覆盖"
        entry.biz_desc = after
    elif op == "set_rule":
        if (entry.usage_rule or "") != (change.get("before") or ""):
            return "口径已被改动，拒绝覆盖"
        entry.usage_rule = after
    elif op == "add_alias":
        add_alias(session, entry.id, change.get("alias") or "", alias_type="term", status="active")
    else:
        return f"未知操作：{op}"

    # `source` 记的是"当前内容最近一次从哪来"，不是"最初从哪来"。
    # 挖掘上线后内容确实来自挖掘，继续写 profile 会让"这条是机器扫出来的还是人给的口径"失真；
    # 最初来源靠冷启动的可重跑性 + 词条名可反查，不需要额外一列。
    entry.source = "mined"
    entry.verified_at = now
    log.info("变更集应用 {} {}（{}）：{}", op, name, operator, after)
    return None


def approve(changeset_id: int, *, operator: str = "web", note: str | None = None) -> dict[str, Any]:
    """审核通过 → 上线：写条目 + 重建发布 + 切 `is_current`。

    没审过就当全采纳（一键通过）；已审过则按上次结论签。
    """
    started = datetime.now()
    with system_session() as s:
        cs = s.get(Changeset, changeset_id)
        if cs is None:
            raise ChangesetNotFound(f"变更集不存在：{changeset_id}")
        if cs.status != DRAFT:
            raise ChangesetError(f"只有 draft 能上线，当前状态是 {cs.status}")

        changes = _changes(cs)
        picked = [c for c in changes if c.get("accepted", True)]
        if not picked:
            raise ChangesetError(
                "一条都没有采纳，不能上线。"
                "如果这批改动都是「覆盖已有内容」，它们默认是未采纳状态 —— "
                "需要在审核页逐条勾选后再上线"
            )

        skipped: list[dict[str, str]] = []
        applied = 0
        for change in picked:
            reason = _apply_one(s, change, operator)
            if reason is None:
                applied += 1
            else:
                skipped.append({"name": change.get("name", ""), "reason": reason})

        if applied == 0:
            # 全部冲突时不签：签下去会重建一份内容相同的发布，污染发布历史
            raise ChangesetError(
                "所有改动都与库里现值冲突，未上线：" + "；".join(f"{s['name']}（{s['reason']}）" for s in skipped)
            )

        cs.status = SIGNED
        cs.signed_by = operator
        cs.signed_at = datetime.now()
        if note:
            cs.note = note
        cs.payload = {**(cs.payload or {}), "changes": changes, "skipped": skipped}

    # 发布在事务外重建：`build_snapshot` 自己开 session，且要读到刚提交的条目
    bundle = build_snapshot(
        created_by=f"changeset:{changeset_id}",
        note=(note or "挖掘上线")[:255],
    )
    with system_session() as s:
        cs = s.get(Changeset, changeset_id)
        if cs is not None:
            cs.release_id = bundle.snapshot_id

    seconds = round((datetime.now() - started).total_seconds(), 2)
    log.info("变更集 #{} 已上线：应用 {} 条 / 跳过 {} 条 → 发布 #{}（{} 条目），耗时 {}s",
             changeset_id, applied, len(skipped), bundle.snapshot_id, bundle.entity_count, seconds)
    return {
        "changeset_id": changeset_id,
        "status": SIGNED,
        "applied": applied,
        "skipped": skipped,
        "release_id": bundle.snapshot_id,
        "entry_count": bundle.entity_count,
        "seconds": seconds,
    }


def discard(changeset_id: int, *, operator: str = "web", note: str | None = None) -> dict[str, Any]:
    """整批作废。不删记录 —— 驳回的知识也是语料（说明模型会怎么想错）。"""
    with system_session() as s:
        cs = s.get(Changeset, changeset_id)
        if cs is None:
            raise ChangesetNotFound(f"变更集不存在：{changeset_id}")
        if cs.status != DRAFT:
            raise ChangesetError(f"只有 draft 能作废，当前状态是 {cs.status}")
        cs.status = DISCARDED
        cs.note = note or cs.note
        cs.reviewed_by = operator
        cs.reviewed_at = datetime.now()
    log.info("变更集 #{} 已作废（操作人 {}）", changeset_id, operator)
    return {"changeset_id": changeset_id, "status": DISCARDED}
