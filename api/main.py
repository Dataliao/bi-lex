"""HTTP 入口。

分层：本文件只做协议转换，取数一律走 `api/service.py`。
S2 提供四条路由：页面、问答、回放、痕迹。
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.responses import HTMLResponse

from api import service
from api.schemas import QueryRequest, QueryResponse, ReplayRequest, TraceItem
from config.settings import settings
from telemetry.logger import get_logger

log = get_logger(__name__)

WEB_INDEX = Path(__file__).resolve().parent.parent / "web" / "index.html"


@asynccontextmanager
async def lifespan(app: FastAPI):  # noqa: ANN201
    ready = service.startup_check()
    log.info(
        "bi-lex 启动 env={} db={} 版本={} 只读账号={}",
        settings.app_env, ready["identity"], ready["server_version"], ready["readonly"],
    )
    scheduler = service.start_scheduler()
    yield
    if scheduler is not None:
        scheduler.shutdown(wait=False)
    service.shutdown()
    log.info("bi-lex 退出")


app = FastAPI(title="bi-lex", version=service.VERSION, lifespan=lifespan)


@app.get("/healthz")
def healthz() -> dict[str, Any]:
    return service.get_health()


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    if WEB_INDEX.exists():
        return WEB_INDEX.read_text(encoding="utf-8")
    return "<h1>bi-lex</h1><p>web/index.html 缺失</p>"


@app.post("/api/query", response_model=QueryResponse)
def api_query(payload: QueryRequest) -> dict[str, Any]:
    return service.query(payload.question)


@app.post("/api/replay")
def api_replay(payload: ReplayRequest) -> dict[str, Any]:
    return service.replay(payload.ids, payload.repeat, payload.name)


@app.get("/api/audit/trace/{trace_id}")
def api_audit_trace(trace_id: str) -> dict[str, Any]:
    result = service.audit_trace(trace_id)
    return result or {"error": "trace 不存在"}


@app.get("/api/audit/entity/{entity_id}")
def api_audit_entity(entity_id: int) -> dict[str, Any]:
    result = service.audit_entity(entity_id)
    return result or {"error": "实体不存在"}


@app.get("/api/review/queue")
def api_review_queue() -> list[dict[str, Any]]:
    return service.review_queue()


@app.get("/api/traces", response_model=list[TraceItem])
def api_traces(limit: int = 20) -> list[dict[str, Any]]:
    return service.traces(min(max(limit, 1), 200))
