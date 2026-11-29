"""ASGI 应用装配。

本文件只做三件事：建 app、挂中间件、注册路由。**不写任何 `@app.get`**：
路由在 `api/routers/`，取数在 `api/services/`，生命周期在 `api/lifespan.py`。

前后端分离：后端只出 JSON，不再返回任何 HTML 页面。
页面工程在 `frontend/`（Vue3 + Vite），开发期用 Vite 代理，生产期由静态服务器托管。
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api import VERSION
from api.lifespan import lifespan
from api.routers import register as register_routers
from config.settings import settings
from telemetry.logger import get_logger

log = get_logger(__name__)

app = FastAPI(title="bi-lex", version=VERSION, lifespan=lifespan)

if settings.cors_origins:
    # 前后端分域部署（Vite :5173 / 网关域名）时需要它；同源部署时列表为空，等于不启用。
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
    )
    log.info("CORS 已启用：{}", ", ".join(settings.cors_origins))

register_routers(app)
