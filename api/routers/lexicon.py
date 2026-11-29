"""词典路由：状态查询 + 页面按钮触发的构建。

状态码语义（前端据此禁用按钮，不必解析业务错误码）：
    200 成功 / 409 已经有一次在跑 / 400 前置条件不满足（例如没有画像快照）
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from api.schemas import LexiconBuildRequest
from api.services import lexicon as lexicon_service

router = APIRouter(tags=["lexicon"])


@router.get("/api/lexicon/status")
def api_lexicon_status() -> dict[str, Any]:
    """`ready=false` 表示还没有词典快照，此时检索拿不到任何条目。"""
    return lexicon_service.lexicon_status()


@router.post("/api/lexicon/build")
def api_lexicon_build(payload: LexiconBuildRequest) -> dict[str, Any]:
    """同步构建（百条到千条量级，秒级完成）。"""
    try:
        return lexicon_service.build_lexicon(payload.promote)
    except lexicon_service.BusyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except lexicon_service.BadRequestError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
