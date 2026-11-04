"""变更集：候选聚合 → 定向回放 → 签署 → 新快照 → 指针切换 / 回滚（S8 ④⑦⑧）。

三条硬规矩：
1. **候选永不直通 active**：`create` 只写 draft，`sign` 要求 `verdict='accept'`，
   而 `verdict` 只能由 `replay` 写 —— 没有任何一条代码路径能跳过回放。
2. **回放期间不建正式快照**：overlay 只在内存里（`engine/evolution/overlay.py`）。
3. **回滚 = 指针回退 + 补偿变更集**：不删历史，只把"把这批别名撤掉"这件事再记一遍。
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import select

from db.models import (
    GoldQuestion,
    LexAlias,
    LexAudit,
    LexChangeset,
    LexEntity,
    LexVersion,
    ReplayItem,
    ReplayRun,
)
from db.session import system_session
from engine.evolution import verdict as verdict_mod
from engine.evolution.overlay import Change, apply_overlay, same_content
from engine.evolution.signals import Proposal
from engine.execute import execute
from lexicon.store import RETRIEVABLE, SnapshotBundle, build_snapshot, current_snapshot_id, load_snapshot
from telemetry.logger import get_logger

log = get_logger(__name__)

MAX_SUBSET = 8
STATUSES_OPEN = ("draft", "replaying", "needs_review")


class ChangesetError(RuntimeError):
    """变更集状态不允许当前操作。宁可报错，也不"顺手"放行。"""


# --------------------------------------------------------------------------
# 建集
# --------------------------------------------------------------------------
def create(
    title: str,
    changes: list[Change],
    *,
    base_snapshot_id: int | None = None,
    operator: str = "evolution",
) -> int:
    base = base_snapshot_id or current_snapshot_id()
    with system_session() as s:
        cs = LexChangeset(
            title=title,
            status="draft",
            base_snapshot_id=base,
            payload={"changes": [c.to_dict() for c in changes], "operator": operator},
        )
        s.add(cs)
        s.flush()
        s.add(
            LexAudit(
                actor=operator, action="changeset_create", target=f"changeset:{cs.id}",
                payload={"title": title, "count": len(changes), "base": base},
            )
        )
        return cs.id


def from_proposals(title: str, proposals: list[Proposal], *, operator: str = "evolution") -> int:
    return create(title, [p.to_change() for p in proposals], operator=operator)


def load(changeset_id: int) -> LexChangeset:
    with system_session() as s:
        cs = s.get(LexChangeset, changeset_id)
        if cs is None:
            raise ChangesetError(f"变更集不存在：{changeset_id}")
        return cs


def changes_of(cs: LexChangeset) -> list[Change]:
    return [Change.from_dict(d) for d in (cs.payload or {}).get("changes", [])]


# --------------------------------------------------------------------------
# 定向回放
# --------------------------------------------------------------------------
@dataclass
class ReplayOutcome:
    run_id: int
    changeset_id: int
    total: int
    qids: list[str]
    verdict: str
    before: dict[str, bool]
    after: dict[str, bool]
    detail: dict[str, Any]
    items: list[dict[str, Any]]

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id, "changeset_id": self.changeset_id, "total": self.total,
            "qids": self.qids, "verdict": self.verdict, "detail": self.detail, "items": self.items,
        }


def affected_subset(changes: list[Change], *, limit: int = MAX_SUBSET) -> list[GoldQuestion]:
    """按"涉及表列"反查金标准题（D5：影响面由变更**自己声明**，不能凭感觉挑题）。

    匹配规则是"表名命中 **或** 列名命中"，按命中强度排序取前 N：
    - 表命中比列命中强（改一张表的知识，影响面主要是用这张表的题）；
    - **宁可选宽不选窄** —— 漏题会让回放看不到退步，而多几道题只是多花几次调用。

    实测教训：`addresses.region` 的别名变更，34 题里**没有任何一题**用到 addresses 表
    （区域都是从 `customers.region` 取的）。若只按表名匹配，子集会空 —— 判据就永远没数据。
    按列名兜底后，B01/B05/C05 会进子集，这才是这道变更的真实影响面。
    """
    tables: set[str] = set()
    columns: set[str] = set()
    for c in changes:
        table = c.payload.get("table")
        column = c.payload.get("column")
        if not table and "." in c.name:
            table = c.name.split(".")[0]
        if not column and "=" in c.name:
            column = c.name.split("=")[0].split(".")[-1]
        if not column and "." in c.name:
            column = c.name.split(".")[-1]
        if table:
            tables.add(table)
        if column:
            columns.add(column)

    with system_session() as s:
        golds = list(s.execute(
            select(GoldQuestion).where(GoldQuestion.enabled.is_(True)).order_by(GoldQuestion.qid)
        ).scalars())

    scored: list[tuple[int, str, GoldQuestion]] = []
    for g in golds:
        table_hits = sum(1 for t in tables if t in g.gold_sql)
        column_hits = sum(1 for c in columns if c in g.gold_sql)
        if not (table_hits or column_hits):
            continue
        scored.append((table_hits * 10 + column_hits, g.qid, g))

    scored.sort(key=lambda x: (-x[0], x[1]))
    return [g for _, _, g in scored[:limit]]


def _gold_rows(gold_sql: str, cache: dict[str, tuple[list[str], list[list[Any]]]]) -> tuple[list[str], list[list[Any]]] | None:
    if gold_sql in cache:
        return cache[gold_sql]
    result = execute(gold_sql)
    value = (result.columns, result.rows) if result.ok else None
    cache[gold_sql] = value
    return value


def replay(
    changeset_id: int,
    *,
    client: Any = None,
    limit: int = MAX_SUBSET,
    persist: bool = True,
) -> ReplayOutcome:
    """基线 vs overlay 逐题跑，写 `replay_run` / `replay_item`，产出三级结论。"""
    from engine.pipeline import answer  # 延迟导入：避免 engine.pipeline ↔ evolution 循环

    cs = load(changeset_id)
    if cs.status not in STATUSES_OPEN + ("rejected",):
        raise ChangesetError(f"变更集 {changeset_id} 当前状态 {cs.status}，不能回放")

    changes = changes_of(cs)
    base_bundle = load_snapshot(cs.base_snapshot_id) or load_snapshot()
    if base_bundle is None:
        raise ChangesetError("基线快照不存在")
    overlay_bundle = apply_overlay(base_bundle, changes)

    subset = affected_subset(changes, limit=limit)
    if not subset:
        log.warning("变更集 {} 没有受影响题目，回放结论按 needs_review 记", changeset_id)

    started = time.perf_counter()
    before: dict[str, bool] = {}
    after: dict[str, bool] = {}
    items: list[dict[str, Any]] = []
    call_failed = 0
    gold_cache: dict[str, tuple[list[str], list[list[Any]]]] = {}

    for gold in subset:
        gold_rows = _gold_rows(gold.gold_sql, gold_cache)
        if gold_rows is None:
            log.error("金标准 SQL 执行失败，题目 {} 跳过（题集本身的问题）", gold.qid)
            continue

        ans_before = answer(gold.question, client=client, bundle=base_bundle, persist=False)
        ans_after = answer(gold.question, client=client, bundle=overlay_bundle, persist=False)

        ok_before = ans_before.exec_ok and verdict_mod.same_result(
            (ans_before.columns, ans_before.rows), gold_rows
        )
        ok_after = ans_after.exec_ok and verdict_mod.same_result(
            (ans_after.columns, ans_after.rows), gold_rows
        )
        if ans_before.error_type == "call_failed" or ans_after.error_type == "call_failed":
            call_failed += 1
            continue  # 调用失败不进分母（C9）

        before[gold.qid] = ok_before
        after[gold.qid] = ok_after
        items.append(
            {
                "gold_question_id": gold.id, "qid": gold.qid,
                "verdict_before": "correct" if ok_before else "wrong",
                "verdict_after": "correct" if ok_after else "wrong",
                "sql_before": ans_before.sql, "sql_after": ans_after.sql,
                "latency_ms": ans_before.latency_ms + ans_after.latency_ms,
            }
        )

    judged = verdict_mod.judge(before, after)
    duration = int((time.perf_counter() - started) * 1000)

    run_id = _save_run(cs, items, before, after, judged, duration, call_failed) if persist else -1
    if persist:
        _mark_replay(cs.id, run_id, judged)

    return ReplayOutcome(
        run_id=run_id, changeset_id=cs.id, total=len(items),
        qids=sorted(before), verdict=judged.verdict, before=before, after=after,
        detail={
            **judged.to_dict(),
            "subset_by": "涉及表列反查",
            "call_failed": call_failed,
            "changes": len(changes),
            "duration_ms": duration,
        },
        items=items,
    )


def _save_run(cs, items, before, after, judged, duration, call_failed) -> int:
    with system_session() as s:
        run = ReplayRun(
            changeset_id=cs.id,
            base_snapshot_id=cs.base_snapshot_id,
            total=len(items),
            correct_before=sum(1 for v in before.values() if v),
            correct_after=sum(1 for v in after.values() if v),
            call_failed=call_failed,
            verdict=judged.verdict,
            duration_ms=duration,
        )
        s.add(run)
        s.flush()
        for item in items:
            s.add(
                ReplayItem(
                    replay_run_id=run.id,
                    gold_question_id=item["gold_question_id"],
                    verdict_before=item["verdict_before"],
                    verdict_after=item["verdict_after"],
                    sql_before=item["sql_before"],
                    sql_after=item["sql_after"],
                    latency_ms=item["latency_ms"],
                )
            )
        return run.id


def _mark_replay(changeset_id: int, run_id: int, judged) -> None:
    with system_session() as s:
        cs = s.get(LexChangeset, changeset_id)
        cs.replay_run_id = run_id
        cs.verdict = judged.verdict
        # accept 保持 draft：还没签署，只是"可以签"
        if judged.verdict == verdict_mod.REJECT:
            cs.status = "rejected"
        elif judged.verdict == verdict_mod.NEEDS_REVIEW:
            cs.status = "needs_review"


# --------------------------------------------------------------------------
# 签署
# --------------------------------------------------------------------------
def sign(changeset_id: int, *, operator: str) -> dict[str, Any]:
    """只有 `accept` 能签。签完立刻物化新快照并切指针 —— 知识在这一刻才真正上线。"""
    cs = load(changeset_id)
    if cs.verdict != verdict_mod.ACCEPT:
        raise ChangesetError(
            f"变更集 {changeset_id} 的回放结论是 {cs.verdict or '未回放'}，不能签署（只接受 accept）"
        )
    if cs.status not in STATUSES_OPEN:
        raise ChangesetError(f"变更集 {changeset_id} 状态 {cs.status}，不能签署")

    applied = _apply_changes(changes_of(cs), operator=operator, changeset_id=cs.id)
    bundle = build_snapshot(created_by=f"changeset:{cs.id}", note=cs.title)

    with system_session() as s:
        row = s.get(LexChangeset, changeset_id)
        row.status = "applied"
        row.candidate_snapshot_id = bundle.snapshot_id
        row.signed_by = operator
        row.signed_at = datetime.now()
        s.add(
            LexAudit(
                actor=operator, action="changeset_signed", target=f"changeset:{cs.id}",
                payload={"snapshot": bundle.snapshot_id, "applied": applied},
            )
        )
    log.info("变更集 {} 已签署 → 快照 {}", changeset_id, bundle.snapshot_id)
    return {"changeset_id": changeset_id, "snapshot_id": bundle.snapshot_id, "applied": applied}


def _apply_changes(changes: list[Change], *, operator: str, changeset_id: int) -> int:
    """把变更落库：`add_alias` → 别名激活；`update_desc` → 改实体描述（带版本与审计）。"""
    applied = 0
    with system_session() as s:
        for change in changes:
            if change.op == "update_desc":
                applied += _apply_desc(s, change, operator=operator, changeset_id=changeset_id)
                continue
            if change.op != "add_alias":
                log.warning("暂不支持上链的操作 {}（{}），跳过", change.op, change.name)
                continue
            entity = s.execute(
                select(LexEntity).filter_by(entity_type=change.entity_type, name=change.name, scope="shared")
            ).scalar_one_or_none()
            if entity is None:
                log.warning("签署时实体已不存在，跳过：{}", change.name)
                continue
            row = s.execute(
                select(LexAlias).filter_by(
                    entity_id=entity.id, alias=change.alias, alias_type="value"
                )
            ).scalar_one_or_none()
            if row is None:
                row = LexAlias(
                    entity_id=entity.id, alias=change.alias or "",
                    alias_type="value", status="active",
                )
                s.add(row)
            else:
                row.status = "active"
            applied += 1
            s.add(
                LexAudit(
                    actor=operator, action="alias_activated", target=f"entity:{entity.id}",
                    payload={"alias": change.alias, "changeset": changeset_id},
                )
            )
    return applied


# --------------------------------------------------------------------------
# 回滚
# --------------------------------------------------------------------------
def rollback(changeset_id: int, *, operator: str) -> dict[str, Any]:
    """指针回退 + 补偿变更集。**不删历史**。"""
    cs = load(changeset_id)
    if cs.status != "applied":
        raise ChangesetError(f"变更集 {changeset_id} 状态 {cs.status}，只有 applied 能回滚")

    reverted = _revert_changes(changes_of(cs), operator=operator, changeset_id=cs.id)
    bundle = build_snapshot(created_by=f"rollback:{cs.id}", note=f"回滚变更集 {cs.id}")

    with system_session() as s:
        row = s.get(LexChangeset, changeset_id)
        row.status = "rolled_back"
        comp = LexChangeset(
            title=f"回滚补偿：{cs.title}",
            status="applied",
            base_snapshot_id=cs.candidate_snapshot_id,
            candidate_snapshot_id=bundle.snapshot_id,
            verdict=verdict_mod.ACCEPT,
            payload={
                "rollback_of": changeset_id,
                "changes": [
                    {**c.to_dict(), "op": "deprecate_alias"} for c in changes_of(cs)
                ],
            },
            signed_by=operator,
            signed_at=datetime.now(),
        )
        s.add(comp)
        s.flush()
        s.add(
            LexAudit(
                actor=operator, action="changeset_rollback", target=f"changeset:{cs.id}",
                payload={"snapshot": bundle.snapshot_id, "reverted": reverted, "compensation": comp.id},
            )
        )
        comp_id = comp.id
    log.info("变更集 {} 已回滚 → 快照 {}（补偿集 {}）", changeset_id, bundle.snapshot_id, comp_id)
    return {
        "changeset_id": changeset_id, "snapshot_id": bundle.snapshot_id,
        "reverted": reverted, "compensation_changeset_id": comp_id,
    }


def _apply_desc(s, change: Change, *, operator: str, changeset_id: int) -> int:
    """改描述也要留版本：`before` 进 `lex_version`，回滚时才有东西可退。"""
    entity = s.execute(
        select(LexEntity).filter_by(entity_type=change.entity_type, name=change.name, scope="shared")
    ).scalar_one_or_none()
    if entity is None:
        log.warning("签署时实体不存在，跳过：{}", change.name)
        return 0

    before = {
        "biz_desc": entity.biz_desc,
        "business_name": entity.business_name,
        "usage_rule": entity.usage_rule,
    }
    for key in ("biz_desc", "business_name", "usage_rule"):
        if key in change.payload:
            setattr(entity, key, change.payload[key])
    entity.version_no += 1
    s.add(
        LexVersion(
            entity_id=entity.id, version_no=entity.version_no, action="update",
            before=before,
            after={k: getattr(entity, k) for k in ("biz_desc", "business_name", "usage_rule")},
            operator=operator, reason=f"changeset {changeset_id} 签署",
        )
    )
    s.add(
        LexAudit(
            actor=operator, action="desc_updated", target=f"entity:{entity.id}",
            payload={"changeset": changeset_id, "before": before},
        )
    )
    return 1


def _revert_changes(changes: list[Change], *, operator: str, changeset_id: int) -> int:
    reverted = 0
    with system_session() as s:
        for change in changes:
            if change.op == "update_desc":
                reverted += _revert_desc(s, change, operator=operator, changeset_id=changeset_id)
                continue
            if change.op != "add_alias":
                continue
            entity = s.execute(
                select(LexEntity).filter_by(entity_type=change.entity_type, name=change.name, scope="shared")
            ).scalar_one_or_none()
            if entity is None:
                continue
            row = s.execute(
                select(LexAlias).filter_by(
                    entity_id=entity.id, alias=change.alias, alias_type="value"
                )
            ).scalar_one_or_none()
            if row is None:
                continue
            row.status = "deprecated"
            reverted += 1
            s.add(
                LexAudit(
                    actor=operator, action="alias_deprecated", target=f"entity:{entity.id}",
                    payload={"alias": change.alias, "changeset": changeset_id},
                )
            )
    return reverted


def _revert_desc(s, change: Change, *, operator: str, changeset_id: int) -> int:
    """从最近的 `lex_version` 里取 `before` 恢复 —— 不依赖调用方记得原值。"""
    entity = s.execute(
        select(LexEntity).filter_by(entity_type=change.entity_type, name=change.name, scope="shared")
    ).scalar_one_or_none()
    if entity is None:
        return 0
    last = s.execute(
        select(LexVersion)
        .filter_by(entity_id=entity.id)
        .order_by(LexVersion.version_no.desc())
        .limit(1)
    ).scalar_one_or_none()
    if last is None or not last.before:
        return 0
    for key in ("biz_desc", "business_name", "usage_rule"):
        if key in last.before:
            setattr(entity, key, last.before[key])
    entity.version_no += 1
    s.add(
        LexVersion(
            entity_id=entity.id, version_no=entity.version_no, action="rollback",
            before=last.after, after=last.before, operator=operator,
            reason=f"changeset {changeset_id} 回滚",
        )
    )
    s.add(
        LexAudit(
            actor=operator, action="desc_reverted", target=f"entity:{entity.id}",
            payload={"changeset": changeset_id},
        )
    )
    return 1


def equivalence_check(changeset_id: int) -> dict[str, Any]:
    """空变更集等价性（S8 验收⑤）：overlay(base, []) 必须与 base 完全同内容。"""
    cs = load(changeset_id)
    base = load_snapshot(cs.base_snapshot_id)
    if base is None:
        raise ChangesetError("基线快照不存在")
    overlay = apply_overlay(base, [])
    return {
        "same_content": same_content(base, overlay),
        "base_snapshot": base.snapshot_id,
        "overlay_fingerprint": overlay.content_hash[:12],
    }


__all__ = [
    "ChangesetError", "ReplayOutcome", "affected_subset", "changes_of", "create",
    "equivalence_check", "from_proposals", "load", "replay", "rollback", "sign",
]
