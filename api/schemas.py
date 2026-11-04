"""请求/响应模型。只描述协议，不含业务逻辑。"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class QueryRequest(BaseModel):
    question: str = Field(min_length=2, max_length=500)


class QueryResponse(BaseModel):
    trace_id: str
    question: str
    sql: str
    columns: list[str]
    rows: list[list[Any]]
    row_count: int
    exec_ok: bool
    error_type: str | None = None
    error_message: str | None = None
    latency_ms: int
    token_in: int
    token_out: int
    snapshot_id: int | None = None
    hits: list[str] = Field(default_factory=list)
    path: str = "generated"
    insufficient: bool = False


class ReplayRequest(BaseModel):
    ids: list[str] | None = None
    repeat: int = Field(default=1, ge=1, le=3)
    name: str = "api-replay"


class TraceItem(BaseModel):
    trace_id: str
    question: str
    path: str
    sql: str | None = None
    exec_ok: bool
    error_type: str | None = None
    row_count: int | None = None
    latency_ms: int | None = None
    snapshot_id: int | None = None
    created_at: str | None = None
