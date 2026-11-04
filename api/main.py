"""HTTP 入口。S1 只提供 `/healthz`，业务路由在后续阶段挂载。

分层：本文件只做协议转换，取数一律走 `api/service.py`。
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI

from api.service import VERSION, get_health, shutdown
from config.settings import settings
from telemetry.logger import get_logger

log = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):  # noqa: ANN201
    h = get_health()
    log.info(
        "bi-lex 启动 env={} db={} system_db={}",
        settings.app_env, h["db_identity"], h["db"],
    )
    yield
    shutdown()
    log.info("bi-lex 退出")


app = FastAPI(title="bi-lex", version=VERSION, lifespan=lifespan)


@app.get("/healthz")
def healthz() -> dict[str, Any]:
    return get_health()
