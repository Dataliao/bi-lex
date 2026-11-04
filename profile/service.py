"""L4 服务层：给生成层用的只读接口。

生成层只拿 `dict`（已渲染好的结构），不持引擎、不写 SQL —— 这是分层测试守的边。
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from db.models import SchemaSnapshot
from db.session import system_session
from telemetry.logger import get_logger

log = get_logger(__name__)


@lru_cache(maxsize=4)
def _load(snapshot_id: int) -> dict[str, Any]:
    with system_session() as s:
        snap = s.get(SchemaSnapshot, snapshot_id)
        if snap is None:
            raise LookupError(f"画像快照不存在：{snapshot_id}")
        return snap.content


def latest_schema_id() -> int | None:
    with system_session() as s:
        row = s.query(SchemaSnapshot.id).order_by(SchemaSnapshot.id.desc()).first()
        return row[0] if row else None


def get_schema(snapshot_id: int | None = None) -> dict[str, Any]:
    sid = snapshot_id or latest_schema_id()
    if sid is None:
        raise LookupError("还没有任何画像快照，先跑一次 profile")
    return _load(sid)


def table_names(snapshot_id: int | None = None) -> list[str]:
    return [t["name"] for t in get_schema(snapshot_id).get("tables", [])]


def invalidate() -> None:
    _load.cache_clear()
