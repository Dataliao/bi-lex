"""审计追溯（S9·UC-13）：从一次查询追到"用了哪几条知识、哪一版"，也能反过来查。

难点在"**当时是哪一版**"：`query_trace` 只存了命中条目 id，版本号会随后的修订变掉。
所以这里不读实体的当前版本，而是按**查询发生的时间**回查 `lex_version`：
取 `created_at <= 查询时间` 里最大的 `version_no`。这样即使条目后来被改了三次，
也能如实回答"那次用的是第几版"。

审计表本身只读（数据库触发器守住 UPDATE/DELETE），这里只追加、不修改。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import select, text

from db.models import LexAudit, LexEntity, LexEvidence, LexVersion, QueryTrace, RepairLog
from db.session import system_session
from telemetry.logger import get_logger

log = get_logger(__name__)


@dataclass
class TraceAudit:
    trace_id: str
    question: str
    path: str
    sql: str | None
    exec_ok: bool
    error_type: str | None
    snapshot_id: int | None
    created_at: datetime | None
    hits: list[dict[str, Any]] = field(default_factory=list)
    repairs: list[dict[str, Any]] = field(default_factory=list)
    call_failed: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "trace_id": self.trace_id, "question": self.question, "path": self.path,
            "sql": self.sql, "exec_ok": self.exec_ok, "error_type": self.error_type,
            "snapshot_id": self.snapshot_id,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "hits": self.hits, "repairs": self.repairs, "call_failed": self.call_failed,
        }


def version_at(entity_id: int, when: datetime) -> dict[str, Any] | None:
    """`when` 时刻生效的版本。回查历史，不读当前值。"""
    with system_session() as s:
        row = s.execute(
            select(LexVersion)
            .where(LexVersion.entity_id == entity_id, LexVersion.created_at <= when)
            .order_by(LexVersion.created_at.desc(), LexVersion.version_no.desc())
            .limit(1)
        ).scalar_one_or_none()
        if row is None:
            return None
        return {
            "version_no": row.version_no, "action": row.action,
            "operator": row.operator, "reason": row.reason,
            "at": row.created_at.isoformat() if row.created_at else None,
            "after": row.after,
        }


def trace_audit(trace_id: str) -> TraceAudit | None:
    """一次查询的完整解释：问题、SQL、命中条目（含当时版本）、修复动作。"""
    with system_session() as s:
        trace = s.execute(select(QueryTrace).filter_by(trace_id=trace_id)).scalar_one_or_none()
        if trace is None:
            return None
        when = trace.created_at or datetime.now()

        hits: list[dict[str, Any]] = []
        for entity_id in trace.hit_entity_ids or []:
            entity = s.get(LexEntity, int(entity_id))
            version = version_at(int(entity_id), when)
            hits.append(
                {
                    "entity_id": int(entity_id),
                    "name": entity.name if entity else None,
                    "entity_type": entity.entity_type if entity else None,
                    "status_now": entity.status if entity else None,
                    "version_no": (version or {}).get("version_no"),
                    "version_action": (version or {}).get("action"),
                    "version_at": (version or {}).get("at"),
                }
            )

        repairs = [
            {
                "attempt": r.attempt, "error_type": r.error_type, "action": r.action,
                "whitelist_hit": r.whitelist_hit, "detail": r.detail,
            }
            for r in s.execute(
                select(RepairLog).filter_by(trace_id=trace_id).order_by(RepairLog.attempt)
            ).scalars()
        ]

        return TraceAudit(
            trace_id=trace.trace_id, question=trace.question, path=trace.path,
            sql=trace.sql_text, exec_ok=trace.exec_ok, error_type=trace.error_type,
            snapshot_id=trace.snapshot_id, created_at=trace.created_at,
            hits=hits, repairs=repairs, call_failed=trace.error_type == "call_failed",
        )


def entity_traces(entity_id: int, *, limit: int = 20) -> list[dict[str, Any]]:
    """反向追溯：这条知识被哪些查询用过（MySQL JSON 数组精确匹配，不做字符串 LIKE）。"""
    with system_session() as s:
        rows = s.execute(
            text(
                "SELECT trace_id, question, exec_ok, error_type, repair_count, created_at "
                "FROM query_trace "
                "WHERE JSON_CONTAINS(hit_entity_ids, CAST(:eid AS JSON)) "
                "ORDER BY id DESC LIMIT :lim"
            ),
            {"eid": str(int(entity_id)), "lim": int(limit)},
        ).all()
    return [
        {
            "trace_id": r[0], "question": r[1], "exec_ok": r[2], "error_type": r[3],
            "repair_count": r[4], "created_at": r[5].isoformat() if r[5] else None,
        }
        for r in rows
    ]


def entity_profile(entity_id: int) -> dict[str, Any] | None:
    """条目档案：状态、时效、版本链、证据卡、审计流水。"""
    with system_session() as s:
        entity = s.get(LexEntity, entity_id)
        if entity is None:
            return None
        versions = [
            {
                "version_no": v.version_no, "action": v.action, "operator": v.operator,
                "reason": v.reason, "at": v.created_at.isoformat() if v.created_at else None,
            }
            for v in s.execute(
                select(LexVersion).filter_by(entity_id=entity_id).order_by(LexVersion.version_no)
            ).scalars()
        ]
        evidences = [
            {
                "seq": e.seq, "kind": e.kind, "claim": e.claim, "confidence": float(e.confidence or 0),
                "source": e.source,
            }
            for e in s.execute(
                select(LexEvidence).filter_by(entity_id=entity_id).order_by(LexEvidence.seq)
            ).scalars()
        ]
        audits = [
            {
                "action": a.action, "actor": a.actor, "at": a.created_at.isoformat() if a.created_at else None,
                "payload": a.payload,
            }
            for a in s.execute(
                select(LexAudit).filter_by(target=f"entity:{entity_id}").order_by(LexAudit.id)
            ).scalars()
        ]
        return {
            "entity_id": entity_id, "name": entity.name, "entity_type": entity.entity_type,
            "status": entity.status, "version_no": entity.version_no,
            "verified_at": entity.last_verified_at.isoformat() if entity.last_verified_at else None,
            "valid_to": entity.valid_to.isoformat() if entity.valid_to else None,
            "versions": versions, "evidences": evidences, "audits": audits,
        }


def recent_audits(limit: int = 50, action: str | None = None) -> list[dict[str, Any]]:
    with system_session() as s:
        query = select(LexAudit).order_by(LexAudit.id.desc()).limit(limit)
        if action:
            query = select(LexAudit).where(LexAudit.action == action).order_by(LexAudit.id.desc()).limit(limit)
        return [
            {
                "id": a.id, "actor": a.actor, "action": a.action, "target": a.target,
                "payload": a.payload, "at": a.created_at.isoformat() if a.created_at else None,
            }
            for a in s.execute(query).scalars()
        ]
