"""痕迹落库。在线→离线的唯一通道，也是演化回路的原料。

写 trace 失败不允许影响问答结果 —— 但**必须**在日志里留下明显的错误等级，
否则"痕迹断了"这件事会静默持续到某天发现演化没数据。
"""

from __future__ import annotations

import uuid
from typing import Any

from db.models import QueryTrace, RepairLog
from db.session import system_session
from telemetry.logger import get_logger

log = get_logger(__name__)


def new_trace_id() -> str:
    return str(uuid.uuid4())


def write_trace(
    *,
    trace_id: str,
    question: str,
    path: str,
    snapshot_id: int | None,
    sql_text: str | None,
    exec_ok: bool,
    error_type: str | None,
    row_count: int | None,
    latency_ms: int,
    token_in: int | None,
    token_out: int | None,
    hit_entity_ids: list[int] | None,
    repair_count: int,
    normalized_hash: str | None = None,
    channel: str = "api",
    qid: str | None = None,
) -> None:
    try:
        with system_session() as s:
            s.add(
                QueryTrace(
                    trace_id=trace_id,
                    question=question,
                    normalized_hash=normalized_hash,
                    path=path,
                    snapshot_id=snapshot_id,
                    sql_text=sql_text,
                    exec_ok=exec_ok,
                    error_type=error_type,
                    row_count=row_count,
                    latency_ms=latency_ms,
                    token_in=token_in,
                    token_out=token_out,
                    hit_entity_ids=hit_entity_ids,
                    repair_count=repair_count,
                    channel=channel,
                    qid=qid,
                )
            )
    except Exception as exc:  # noqa: BLE001
        log.error("trace 落库失败 trace_id={} err={}", trace_id, type(exc).__name__)


def write_repair(
    *,
    trace_id: str,
    attempt: int,
    error_type: str,
    action: str,
    before_sql: str | None,
    after_sql: str | None,
    whitelist_hit: bool,
    detail: dict[str, Any] | None = None,
) -> None:
    """修复动作落库。**失败也要落** —— "决定不修"同样是决策，不记就永远不知道为什么错。"""
    try:
        with system_session() as s:
            s.add(
                RepairLog(
                    trace_id=trace_id,
                    attempt=attempt,
                    error_type=error_type[:32],
                    action=action[:32],
                    before_sql=before_sql,
                    after_sql=after_sql,
                    whitelist_hit=whitelist_hit,
                    detail=detail,
                )
            )
    except Exception as exc:  # noqa: BLE001
        log.error("repair_log 落库失败 trace_id={} err={}", trace_id, type(exc).__name__)


def recent_traces(
    limit: int = 20,
    channels: list[str] | None = None,
    has_qid: bool | None = None,
) -> list[dict[str, Any]]:
    """最近痕迹。

    过滤都在**数据库层**做而不是取回来再筛：否则前 20 条全是 pytest 记录时，
    筛完就是空的，而真正的使用记录在更早的位置，`limit` 失去意义。

    `has_qid` 区分回归题与自由提问 —— 比"拿问题文本去题库里反查"可靠，
    因为同一句话既可能是题库题、也可能是用户手打的。
    """
    with system_session() as s:
        query = s.query(QueryTrace)
        if channels:
            query = query.filter(QueryTrace.channel.in_(channels))
        if has_qid is True:
            query = query.filter(QueryTrace.qid.isnot(None))
        elif has_qid is False:
            query = query.filter(QueryTrace.qid.is_(None))
        rows = query.order_by(QueryTrace.id.desc()).limit(limit).all()
        return [
            {
                "trace_id": r.trace_id,
                "question": r.question,
                "path": r.path,
                "sql": r.sql_text,
                "exec_ok": r.exec_ok,
                "error_type": r.error_type,
                "row_count": r.row_count,
                "latency_ms": r.latency_ms,
                "token_in": r.token_in,
                "token_out": r.token_out,
                "snapshot_id": r.snapshot_id,
                "channel": r.channel,
                "qid": r.qid,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ]
