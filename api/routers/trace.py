"""痕迹路由：最近问答列表 + 单条详情。

痕迹是**只读**的：不提供删除与修改。删了一条痕迹，就等于删掉了"这次为什么错"的证据。
保留策略交给运维（按 `created_at` 归档），不放在接口里。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from api.services import trace as trace_service

router = APIRouter(tags=["trace"])


@router.get("/api/traces")
def api_traces(
    limit: int = Query(default=50, ge=1, le=200),
    channel: str | None = Query(default=None, description="api / cli / test / eval"),
    only_failed: bool = Query(default=False),
) -> list[dict[str, Any]]:
    """最近的问答痕迹（新的在前）。`channel` 用来把回归跑出来的记录分开。"""
    return trace_service.recent(limit, channel=channel, only_failed=only_failed)


@router.get("/api/traces/{trace_id}")
def api_trace_detail(trace_id: str) -> dict[str, Any]:
    """单条痕迹：SQL、错误原文、修复动作、命中条目。"""
    try:
        return trace_service.detail(trace_id)
    except trace_service.TraceNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
