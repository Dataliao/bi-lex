"""每日巡检（S9）：过期降权、失效标记、异常条目进复核队列。

三条不许违反的规矩：
1. **过期不等于作废**：到期的条目只降权（`stale` 仍在 `RETRIEVABLE` 里），不摘出召回池。
   真正摘掉的只有 `deprecated`，那需要人明确判断。
2. **没有核验时间就不动它**：缺信息不是"过期"的证据，误杀比漏杀贵。
3. **巡检必须留痕**：每次 `stale` 与进队列都写 `lex_audit`，否则"为什么这条降权了"永远查不清。

巡检完如果状态有变，**重建快照** —— 权重是物化在快照 item 上的，不重建线上看不到变化。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import select

from config.settings import settings
from db.models import LexAudit, LexEntity, QueryTrace
from db.session import system_session
from lexicon.freshness import needs_stale, next_verify_due, parse_day
from lexicon.store import build_snapshot, transition
from telemetry.logger import get_logger

log = get_logger(__name__)


@dataclass
class PatrolReport:
    dry_run: bool
    today: str
    checked: int = 0
    stale_marked: list[str] = field(default_factory=list)
    due_soon: list[str] = field(default_factory=list)
    review_queued: list[dict[str, Any]] = field(default_factory=list)
    snapshot_rebuilt: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "dry_run": self.dry_run, "today": self.today, "checked": self.checked,
            "stale_marked": self.stale_marked, "due_soon": self.due_soon,
            "review_queued": self.review_queued, "snapshot_rebuilt": self.snapshot_rebuilt,
        }


def run(*, dry_run: bool = False, today: date | None = None, rebuild: bool = True) -> PatrolReport:
    today = today or date.today()
    report = PatrolReport(dry_run=dry_run, today=today.isoformat())

    with system_session() as s:
        entities = list(
            s.execute(
                select(LexEntity).where(LexEntity.status.in_(("active", "validating")))
            ).scalars()
        )
        report.checked = len(entities)

        for entity in entities:
            due = next_verify_due(entity.last_verified_at, today)
            if needs_stale(entity.status, entity, today):
                report.stale_marked.append(entity.name)
                if not dry_run:
                    transition(
                        s, entity, "stale", operator="patrol",
                        reason=f"超过 {settings.freshness_stale_days} 天未核验或有效期已过（降权，不摘出召回池）",
                    )
            elif due is not None and due <= today:
                report.due_soon.append(entity.name)

        if not dry_run:
            report.review_queued = _queue_reviews(s, today)
            _audit_patrol(s, report)

    if not dry_run and rebuild and (report.stale_marked or report.review_queued):
        bundle = build_snapshot(created_by="patrol", note=f"巡检 {report.today}")
        report.snapshot_rebuilt = bundle.snapshot_id

    log.info(
        "巡检完成：检查 {} 条，标记 stale {} 条，待核验 {} 条，入复核 {} 条，重建快照 {}",
        report.checked, len(report.stale_marked), len(report.due_soon),
        len(report.review_queued), report.snapshot_rebuilt,
    )
    return report


# --------------------------------------------------------------------------
# "命中后被改写率"→ 复核队列
# --------------------------------------------------------------------------
def rewrite_stats(days: int = 30, today: date | None = None) -> dict[int, dict[str, Any]]:
    """每条知识被命中后仍然失败的比率。

    "失败"取三种：执行失败、走过修复、模型主动澄清。三者都意味着这条知识没能让模型一次答对。
    """
    today = today or date.today()
    since = datetime.combine(today - timedelta(days=days), datetime.min.time())
    stats: dict[int, dict[str, Any]] = {}

    with system_session() as s:
        traces = s.execute(
            select(QueryTrace).where(QueryTrace.created_at >= since)
        ).scalars()
        for trace in traces:
            ids = trace.hit_entity_ids or []
            if not ids:
                continue
            bad = bool(
                (not trace.exec_ok)
                or (trace.repair_count or 0) > 0
                or trace.error_type in ("insufficient", "guard_failed")
            )
            for entity_id in ids:
                slot = stats.setdefault(int(entity_id), {"hits": 0, "bad": 0})
                slot["hits"] += 1
                slot["bad"] += 1 if bad else 0

    for slot in stats.values():
        slot["rate"] = round(slot["bad"] / slot["hits"], 4) if slot["hits"] else 0.0
    return stats


def _queue_reviews(session, today: date) -> list[dict[str, Any]]:
    stats = rewrite_stats(today=today)
    queued: list[dict[str, Any]] = []

    pending = _pending_targets(session)

    for entity_id, slot in sorted(stats.items()):
        if slot["hits"] < settings.patrol_min_hits:
            continue  # 样本太小，不下结论
        if slot["rate"] < settings.patrol_rewrite_rate:
            continue
        target = f"entity:{entity_id}"
        if target in pending:
            continue
        session.add(
            LexAudit(
                actor="patrol", action="review_queued", target=target,
                payload={**slot, "reason": "命中后仍失败的比率超过阈值", "queued_on": today.isoformat()},
            )
        )
        queued.append({"entity_id": entity_id, **slot})
    return queued


def _audit_patrol(session, report: PatrolReport) -> None:
    session.add(
        LexAudit(
            actor="patrol", action="patrol_run", target="patrol",
            payload={
                "today": report.today, "checked": report.checked,
                "stale": len(report.stale_marked), "due_soon": len(report.due_soon),
                "queued": len(report.review_queued),
            },
        )
    )


# --------------------------------------------------------------------------
# 复核队列（给人看的）
# --------------------------------------------------------------------------
REVIEW_ACTIONS = ("review_queued", "review_resolved")


def _latest_review_rows(session, actions: tuple[str, ...] = REVIEW_ACTIONS) -> dict[str, LexAudit]:
    """每个 target 最新的一条复核记录。

    审计表只读，所以"已处理"不能靠改原记录，只能靠**追加**一条 `review_resolved`；
    判断是否还挂着，取决于两种记录里哪一条更晚。
    """
    latest: dict[str, LexAudit] = {}
    for row in session.execute(
        select(LexAudit).where(LexAudit.action.in_(actions)).order_by(LexAudit.id)
    ).scalars():
        latest[row.target] = row
    return latest


def _pending_targets(session) -> set[str]:
    return {
        target
        for target, row in _latest_review_rows(session).items()
        if row.action == "review_queued"
    }


def review_queue() -> list[dict[str, Any]]:
    """未处理的复核条目。带条目名与最近核验时间，人能直接判断"该重核还是该改"。"""
    out: list[dict[str, Any]] = []
    with system_session() as s:
        latest = _latest_review_rows(s)
        rows = [
            row for target, row in latest.items() if row.action == "review_queued"
        ]
        rows.sort(key=lambda r: r.id, reverse=True)
        for row in rows:
            payload = row.payload or {}
            entity_id = int(str(row.target).split(":")[-1])
            entity = s.get(LexEntity, entity_id)
            out.append(
                {
                    "entity_id": entity_id,
                    "name": entity.name if entity else None,
                    "status": entity.status if entity else None,
                    "hits": payload.get("hits"),
                    "bad": payload.get("bad"),
                    "rate": payload.get("rate"),
                    "last_verified_at": (
                        entity.last_verified_at.date().isoformat()
                        if entity and entity.last_verified_at else None
                    ),
                    "next_due": (
                        next_verify_due(entity.last_verified_at).isoformat()
                        if entity and entity.last_verified_at else None
                    ),
                    "queued_at": row.created_at.isoformat() if row.created_at else None,
                }
            )
    return out


def resolve_review(entity_id: int, *, operator: str, note: str = "") -> None:
    """把复核标记为已处理 —— 追加一条记录，不改历史（审计表只读）。"""
    with system_session() as s:
        s.add(
            LexAudit(
                actor=operator, action="review_resolved", target=f"entity:{entity_id}",
                payload={"note": note},
            )
        )


def verify(entity_id: int, *, operator: str, valid_days: int | None = None) -> dict[str, Any]:
    """人工/自动核验：刷新 `last_verified_at`；若原来是 `stale`，回到 `active`。"""
    with system_session() as s:
        entity = s.get(LexEntity, entity_id)
        if entity is None:
            raise LookupError(f"实体不存在：{entity_id}")
        before_status = entity.status
        now = datetime.now()
        entity.last_verified_at = now
        entity.valid_from = entity.valid_from or now
        entity.valid_to = (
            datetime.combine(now.date() + timedelta(days=valid_days), datetime.min.time())
            if valid_days else None
        )
        if before_status == "stale":
            transition(s, entity, "active", operator=operator, reason="复核通过，恢复生效（权重恢复）")
        s.add(
            LexAudit(
                actor=operator, action="entity_verified", target=f"entity:{entity_id}",
                payload={
                    "verified_at": now.isoformat(), "valid_days": valid_days,
                    "status_before": before_status, "status_after": entity.status,
                },
            )
        )
        return {
            "entity_id": entity_id, "status_before": before_status,
            "status_after": entity.status, "verified_at": now.date().isoformat(),
        }


def due_report(today: date | None = None) -> list[dict[str, Any]]:
    """到期清单：该核的、已经过期的，按紧急度排。给控制台/巡检报表用。"""
    today = today or date.today()
    out: list[dict[str, Any]] = []
    with system_session() as s:
        for entity in s.execute(select(LexEntity)).scalars():
            due = next_verify_due(entity.last_verified_at, today)
            if due is None:
                continue
            valid_to = parse_day(entity.valid_to.isoformat() if entity.valid_to else None)
            overdue = valid_to is not None and valid_to < today
            out.append(
                {
                    "entity_id": entity.id, "name": entity.name, "status": entity.status,
                    "verified_at": entity.last_verified_at.date().isoformat() if entity.last_verified_at else None,
                    "next_due": due.isoformat(),
                    "days_overdue": (today - due).days,
                    "valid_to": valid_to.isoformat() if valid_to else None,
                    "expired": overdue,
                }
            )
    out.sort(key=lambda r: (-int(r["expired"]), -r["days_overdue"]))
    return out
