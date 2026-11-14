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
    # 历史记录必须能看出"这次跑得贵不贵"：token 与耗时是同一组成本指标，
    # 只给耗时不给 token，就无法判断慢是模型慢还是 prompt 太胖。
    token_in: int | None = None
    token_out: int | None = None
    snapshot_id: int | None = None
    channel: str = "api"
    qid: str | None = None
    created_at: str | None = None


class DiagnoseRequest(BaseModel):
    """测试台只有自由提问：给问题就跑一次完整链路。

    没有 `qid` 了 —— 题库与按题判定属于回归流水线，测试台不再承担。
    """

    question: str = Field(min_length=2, max_length=500)
    use_vector: bool = True


class LexiconBuildRequest(BaseModel):
    """构建词典。

    `promote=True` 是**开发期直通**：candidate 一步放行到 active 才进检索。
    生产必须传 false —— 放行属于人工审核决策，不能由一次点击完成。
    """

    promote: bool = True
