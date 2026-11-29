"""主链路路由：/api/query（问一次）。

真实消耗模型调用，没有缓存、没有 dry-run —— 前端按钮必须说清楚这一点。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from api.schemas import QueryRequest, QueryResponse
from api.services import query as query_service

router = APIRouter(tags=["query"])


@router.post("/api/query", response_model=QueryResponse)
def api_query(payload: QueryRequest) -> dict[str, Any]:
    """`include_detail=true` 时额外返回召回明细 / Prompt 原文 / 守卫判定（测试台用）。"""
    return query_service.query(
        payload.question,
        include_detail=payload.include_detail,
        use_vector=payload.use_vector,
    )
