"""GET /healthz —— 服务与依赖的可达性总览（前端顶栏与部署探活共用）。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from api.services import health as health_service

router = APIRouter(tags=["health"])


@router.get("/healthz")
def healthz() -> dict[str, Any]:
    return health_service.get_health()
