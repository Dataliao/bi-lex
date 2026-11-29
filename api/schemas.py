"""请求/响应模型。只描述协议，不含业务逻辑。

精简原则：**一个模型对应一个还在的接口**。
`ReplayRequest` / `DiagnoseRequest` 随回放与诊断接口一起删除了 —— 留着的模型不会报错，
只会让人以为"这些接口还在，只是没写路由"。
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class QueryRequest(BaseModel):
    """一次问答。

    `include_detail=True` 才返回链路中间结果（召回明细 / Prompt 原文 / 守卫判定）。
    默认关闭：那部分有 5k 字符上下，对脚本与批处理是纯负担，只有测试台需要。
    """

    question: str = Field(min_length=2, max_length=500)
    include_detail: bool = False
    # 关掉就只走 AC 精确匹配；页面上的「向量召回」开关直接落到这里，
    # 不做成"开关存在但后端没接"的样子。
    use_vector: bool = True


class QueryResponse(BaseModel):
    """一次问答的完整结果。

    字段与 `engine.pipeline.Answer.to_dict()` 一一对应 —— 曾经这里少写了几项
    （`repairs` / `repair_count` / `prompt_chars`），pydantic 会把多出来的键悄悄裁掉，
    表现为"后端明明返回了修复动作，页面永远看不到"。
    """

    trace_id: str
    question: str
    sql: str
    columns: list[str] = Field(default_factory=list)
    rows: list[list[Any]] = Field(default_factory=list)
    row_count: int = 0
    exec_ok: bool = False
    error_type: str | None = None
    error_message: str | None = None
    latency_ms: int = 0
    token_in: int = 0
    token_out: int = 0
    snapshot_id: int | None = None
    schema_id: int | None = None
    hits: list[str] = Field(default_factory=list)
    hit_entity_ids: list[int] = Field(default_factory=list)
    repair_count: int = 0
    repairs: list[dict[str, Any]] = Field(default_factory=list)
    path: str = "generated"
    insufficient: bool = False
    normalized_hash: str = ""
    prompt_chars: int = 0
    # 只有 `include_detail=True` 才有
    detail: dict[str, Any] | None = None


class LexiconBuildRequest(BaseModel):
    """构建词典。

    `promote=True` 是**开发期直通**：candidate 一步放行到 active 才进检索。
    生产必须传 false —— 放行属于人工审核决策，不能由一次点击完成。
    """

    promote: bool = True


class MineRequest(BaseModel):
    """投喂一条"问题 + 正确 SQL"，让挖掘 Agent 反推知识。

    `sql` 只做长度与判据层的粗筛，真正的只读校验在 `engine.guard`：
    挖掘虽然不执行 SQL，但把删表语句当"知识出处"存进库，一样会误导下游。
    """

    question: str = Field(min_length=2, max_length=500)
    sql: str = Field(min_length=6, max_length=8000)
    operator: str = Field(default="web", max_length=64)


class ReviewDecideRequest(BaseModel):
    """逐条采纳 / 驳回。

    `accepted=None` 表示"只报驳回"：把 `rejected` 里的置否，其余保持原状。
    前端因此不必每次重传完整下标列表。
    """

    accepted: list[int] | None = None
    rejected: list[int] = Field(default_factory=list)
    note: str | None = Field(default=None, max_length=500)


class ReviewNoteRequest(BaseModel):
    """上线 / 作废时的一句话备注（可为空）。"""

    note: str | None = Field(default=None, max_length=500)
    operator: str = Field(default="web", max_length=64)
