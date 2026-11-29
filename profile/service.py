"""L4 服务层：给生成层用的只读接口。

生成层只拿 `dict`（已渲染好的结构），不持引擎、不写 SQL —— 这是分层测试守的边。
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from sqlalchemy import select

from config.settings import settings
from db.models import ProfSnapshot, ProfSource
from db.session import system_session
from telemetry.logger import get_logger

log = get_logger(__name__)


@lru_cache(maxsize=4)
def _load(snapshot_id: int) -> dict[str, Any]:
    with system_session() as s:
        snap = s.get(ProfSnapshot, snapshot_id)
        if snap is None:
            raise LookupError(f"画像快照不存在：{snapshot_id}")
        return snap.content


def latest_schema_id() -> int | None:
    """**当前业务库身份**下的最新画像快照。

    必须按身份过滤，不能只按 id 倒序：换库后旧库的快照仍留在系统库里，
    取到它就会拿另一套表结构去生成 SQL —— 表名全对不上，而签名、维度、口径
    看起来都"很正常"。这是切库时最危险的一处静默错位。
    """
    identity = settings.db_identity()
    with system_session() as s:
        return s.execute(
            select(ProfSnapshot.id)
            .join(ProfSource, ProfSnapshot.source_id == ProfSource.id)
            .where(ProfSource.db_identity == identity)
            .order_by(ProfSnapshot.id.desc())
            .limit(1)
        ).scalar_one_or_none()


def foreign_snapshot_identities() -> list[str]:
    """系统库里存在、但不属于当前业务库的快照身份。

    切库后这些快照不会被复用（见 `latest_schema_id`），留着只是历史；
    打日志是为了让"为什么又要重采一遍"有答案，而不是让人怀疑冷启动失效。
    """
    identity = settings.db_identity()
    with system_session() as s:
        rows = s.execute(
            select(ProfSource.db_identity)
            .join(ProfSnapshot, ProfSnapshot.source_id == ProfSource.id)
            .where(ProfSource.db_identity != identity)
            .distinct()
        ).scalars().all()
    return sorted(set(rows))


def get_schema(snapshot_id: int | None = None) -> dict[str, Any]:
    sid = snapshot_id or latest_schema_id()
    if sid is None:
        raise LookupError("还没有任何画像快照，先跑一次 profile")
    return _load(sid)
