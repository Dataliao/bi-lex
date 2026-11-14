"""HTTP 入口。

分层：本文件只做协议转换，取数一律走 `api/service.py`。
S2 提供四条路由：页面、问答、回放、痕迹。
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse

from api import service
from api.schemas import (
    DiagnoseRequest,
    LexiconBuildRequest,
    QueryRequest,
    QueryResponse,
    ReplayRequest,
    TraceItem,
)
from config.settings import settings
from telemetry.logger import get_logger

log = get_logger(__name__)

WEB_INDEX = Path(__file__).resolve().parent.parent / "web" / "index.html"


@asynccontextmanager
async def lifespan(app: FastAPI):  # noqa: ANN201
    # 先确保系统表存在，再跑自检 —— 自检本身要查 data_source，缺表时报错会误导成代码 bug。
    tables = service.bootstrap_system_tables()
    log.info(
        "系统表自举结果：库={} 已存在={}/{} 本次新建={} 仍缺失={}",
        tables["database"],
        len(tables["existing"]),
        tables["total"],
        len(tables["created"]),
        len(tables["missing"]),
    )
    ready = service.startup_check()
    log.info(
        "bi-lex 启动 env={} db={} 版本={} 只读账号={}",
        settings.app_env, ready["identity"], ready["server_version"], ready["readonly"],
    )
    # 画像放在自检之后：要连业务库扫元数据，得先确认业务库可达且身份一致。
    profile = service.bootstrap_profile()
    log.info(
        "冷启动画像结果：源={} 跳过={} snapshot={} 表={} 列={}",
        profile["source"],
        profile["skipped"],
        profile["snapshot_id"],
        profile["tables"],
        profile["columns"],
    )
    # 词典不自动灌：bootstrap 产出的是 candidate，放行是人的判断（生产要走变更集 + 回放 + 签署）。
    if service.lexicon_snapshot_id() is None:
        log.warning(
            "词典为空：检索不到业务术语，生成的 SQL 只能靠 schema 硬猜。"
            "依次执行 tools/cli.py lexicon bootstrap → lexicon promote（开发期放行，会自动重建快照）"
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
def api_traces(
    limit: int = 20, channels: str | None = None, has_qid: bool | None = None
) -> list[dict[str, Any]]:
    """`channels` 逗号分隔（api,eval,replay,cli）；`has_qid` 区分回归题与自由提问。

    过滤必须在数据库层做 —— 取回来再筛的话，前 20 条全是测试记录时筛完就空了。
    """
    picked = [c.strip() for c in channels.split(",") if c.strip()] if channels else None
    return service.traces(min(max(limit, 1), 200), picked, has_qid)


# --------------------------------------------------------------------------
# 测试台：链路诊断（只读，会真实调一次模型）
# --------------------------------------------------------------------------
@app.post("/api/eval/diagnose")
def api_eval_diagnose(payload: DiagnoseRequest) -> dict[str, Any]:
    """会真实调用一次模型，前端超时不得低于 180s。"""
    return service.eval_diagnose(payload.question, payload.use_vector)


# --------------------------------------------------------------------------
# 词典：状态查询 + 页面按钮触发的构建
# --------------------------------------------------------------------------
@app.get("/api/lexicon/status")
def api_lexicon_status() -> dict[str, Any]:
    """`ready=false` 表示还没有词典快照，此时检索拿不到任何条目。"""
    return service.lexicon_status()


@app.post("/api/lexicon/build")
def api_lexicon_build(payload: LexiconBuildRequest) -> dict[str, Any]:
    """同步构建（百条到千条量级，秒级完成）。

    409 = 已经有一次在跑（连点两下），400 = 前置条件不满足（例如没有画像）。
    用状态码而不是 200+error 字段，是为了让前端不必解析业务错误码。
    """
    try:
        return service.build_lexicon(payload.promote)
    except service.BusyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except service.BadRequestError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
