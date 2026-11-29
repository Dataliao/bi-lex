"""痕迹用例：列表与单条详情。

留着它是因为两件事只有这里能回答：
1. "刚才那次为什么错了" —— 结果、SQL、错误类型、修复动作，一条记录看全；
2. "哪些问题反复失败" —— 挖掘该从哪下手，靠的是这份清单，不是记忆。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from db.models import QueryTrace
from db.session import system_session
from telemetry.logger import get_logger

log = get_logger(__name__)


class TraceNotFound(LookupError):
    """指定的 trace 不存在 —— 路由层映射成 404。"""


def _row(t: QueryTrace, *, with_sql: bool = False) -> dict[str, Any]:
    out: dict[str, Any] = {
        "trace_id": t.trace_id,
        "question": t.question,
        "path": t.path,
        "channel": t.channel,
        "qid": t.qid,
        "exec_ok": bool(t.exec_ok),
        "error_type": t.error_type,
        "insufficient": bool(t.insufficient),
        "row_count": t.row_count,
        "latency_ms": t.latency_ms,
        "token_in": t.token_in,
        "token_out": t.token_out,
        "repair_count": t.repair_count,
        "snapshot_id": t.snapshot_id,
        "created_at": t.created_at.isoformat() if t.created_at else None,
    }
    if with_sql:
        out["sql"] = t.sql_text
        out["error_message"] = t.error_message
        out["hit_entity_ids"] = list(t.hit_entity_ids or [])
        out["repairs"] = list(t.repairs or [])
        out["prompt_chars"] = t.prompt_chars
    return out


def recent(
    limit: int = 50,
    *,
    channel: str | None = None,
    only_failed: bool = False,
) -> list[dict[str, Any]]:
    """最近的问答痕迹（新的在前）。

    `channel` 过滤不是装饰：不区分的话，回归脚本跑一轮会把页面上的历史冲掉，
    人就再也找不到自己刚问的那一条。
    """
    with system_session() as s:
        stmt = select(QueryTrace).order_by(QueryTrace.id.desc()).limit(max(1, min(limit, 200)))
        if channel:
            stmt = stmt.where(QueryTrace.channel == channel)
        if only_failed:
            stmt = stmt.where(QueryTrace.exec_ok.is_(False))
        return [_row(t) for t in s.execute(stmt).scalars().all()]


def detail(trace_id: str) -> dict[str, Any]:
    """单条痕迹的完整内容（含 SQL、错误原文、修复动作）。"""
    with system_session() as s:
        t = s.execute(select(QueryTrace).filter_by(trace_id=trace_id)).scalar_one_or_none()
        if t is None:
            raise TraceNotFound(f"痕迹不存在：{trace_id}")
        return _row(t, with_sql=True)
