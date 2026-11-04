"""健康检查的取数逻辑。

路由层（`api/main.py`）只做协议转换，不直接碰数据库 —— 这是分层测试要守的边界。
"""

from __future__ import annotations

from typing import Any

from config.settings import settings
from db.models import LexPointer
from db.session import dispose_all, ping_both, system_session
from telemetry.logger import get_logger

log = get_logger(__name__)
VERSION = "0.6.0-s9"


def current_snapshot_id() -> int | None:
    """表还没建、库还没连上都不能拖垮健康检查 —— 返回 None 即可。"""
    try:
        with system_session() as s:
            ptr = s.get(LexPointer, 1)
            return ptr.current_snapshot_id if ptr else None
    except Exception as exc:  # noqa: BLE001
        log.debug("读取快照指针失败（表可能尚未创建）：{}", type(exc).__name__)
        return None


def get_health() -> dict[str, Any]:
    db_status = ping_both()
    return {
        "status": "ok" if all(v == "ok" for v in db_status.values()) else "degraded",
        "version": VERSION,
        "env": settings.app_env,
        "db": db_status,
        "db_identity": settings.db_identity(),
        "llm_configured": bool(settings.llm_api_key.get_secret_value() and settings.llm_model),
        "snapshot_id": current_snapshot_id(),
    }


def startup_check() -> dict:
    """启动自检：连得上、身份一致、账号是否只读。

    任何一条不满足都抛异常让进程起不来 —— 带病启动的代价是后面每个阶段都难查（C3）。
    """
    from profile.source import assert_ready

    check = assert_ready()
    return {
        "identity": check.identity,
        "server_version": check.server_version,
        "readonly": check.readonly,
        "warnings": check.warnings,
    }


def start_scheduler() -> Any:
    """每日巡检调度。放在 service 层，是因为路由层不许碰 engine（分层守卫）。"""
    from config.settings import settings

    if not settings.patrol_enabled:
        return None
    from apscheduler.schedulers.background import BackgroundScheduler

    from engine.patrol import run as run_patrol

    scheduler = BackgroundScheduler(timezone="Asia/Shanghai")
    scheduler.add_job(
        run_patrol, "cron", hour=settings.patrol_hour, minute=0,
        id="daily_patrol", replace_existing=True, kwargs={"dry_run": False},
    )
    scheduler.start()
    get_logger(__name__).info("巡检已启用：每天 {}:00 执行", settings.patrol_hour)
    return scheduler


def shutdown() -> None:
    """连接池回收。放在这里而不是路由层，是为了让 api/main.py 完全不碰 db。"""
    dispose_all()


# --------------------------------------------------------------------------
# S2 业务入口（路由层只调用这里）
# --------------------------------------------------------------------------
def query(question: str) -> dict:
    from engine.pipeline import answer

    return answer(question).to_dict()


def replay(ids: list[str] | None, repeat: int, name: str) -> dict:
    from engine.replay import replay as run_replay

    return run_replay(ids=ids, repeat=repeat, name=name).to_dict()


def audit_trace(trace_id: str) -> dict | None:
    from engine.audit import trace_audit

    result = trace_audit(trace_id)
    return result.to_dict() if result else None


def audit_entity(entity_id: int) -> dict | None:
    from engine.audit import entity_profile, entity_traces

    profile = entity_profile(entity_id)
    if profile is None:
        return None
    profile["recent_traces"] = entity_traces(entity_id, limit=10)
    return profile


def review_queue() -> list[dict]:
    from engine.patrol import review_queue as queue

    return queue()


def traces(limit: int = 20) -> list[dict]:
    from engine.trace import recent_traces

    return recent_traces(limit)
