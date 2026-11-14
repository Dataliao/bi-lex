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


def bootstrap_system_tables() -> dict:
    """启动时补齐知识库表（缺表即建，日志按业务分类逐组输出）。

    必须跑在 `startup_check()` 之前：自检第一条就查 `data_source`，
    表不存在时报的是"Table doesn't exist"，看起来像代码 bug，实际是库还没建。
    放在 service 层是因为入口与路由都不许直接碰 db（分层守卫）。
    """
    from db.bootstrap import ensure_system_tables

    return ensure_system_tables().to_dict()


def bootstrap_profile() -> dict:
    """冷启动画像：一张快照都没有时采集一次，否则跳过。

    必须跑在 `startup_check()` 之后：画像要连业务库扫元数据，
    得先确认业务库可达、身份一致，否则采出来的东西没有意义。
    """
    from profile.coldstart import ensure_profile

    return ensure_profile().to_dict()


def lexicon_snapshot_id() -> int | None:
    """词典快照指针。为空就说明检索层没有可用条目 —— 启动日志要把它说清楚。"""
    from lexicon.store import current_snapshot_id

    try:
        return current_snapshot_id()
    except Exception as exc:  # noqa: BLE001  词典读不到不该挡住启动，健康检查会如实报
        log.debug("读取词典快照指针失败：{}", type(exc).__name__)
        return None


# --------------------------------------------------------------------------
# 词典（页面「构建词典」按钮的取数侧）
# --------------------------------------------------------------------------
class BusyError(RuntimeError):
    """已有一次构建在跑 —— 路由层映射成 409，前端据此禁用按钮。"""


class BadRequestError(RuntimeError):
    """前置条件不满足（例如还没有画像快照）—— 路由层映射成 400。"""


def lexicon_status() -> dict[str, Any]:
    """词典现状：指针 / 快照条目数 / 库内状态分布 / 画像快照 id。

    页面靠 `ready` 判断要不要把「构建词典」按钮亮出来；
    `by_status` 用来看"构建了但没放行"（candidate 很多、active 为 0）。
    """
    from sqlalchemy import func, select

    from db.models import LexAlias, LexEntity, LexSnapshot
    from lexicon.store import current_snapshot_id
    from profile.service import latest_schema_id

    with system_session() as s:
        snapshot_id = current_snapshot_id()
        snap = s.get(LexSnapshot, snapshot_id) if snapshot_id else None
        by_status = {
            str(status): int(count)
            for status, count in s.execute(
                select(LexEntity.status, func.count()).group_by(LexEntity.status)
            ).all()
        }
        total_entities = int(s.scalar(select(func.count()).select_from(LexEntity)) or 0)
        total_aliases = int(s.scalar(select(func.count()).select_from(LexAlias)) or 0)

    return {
        "snapshot_id": snapshot_id,
        "ready": snapshot_id is not None,
        "entity_count": int(snap.entity_count or 0) if snap else 0,
        "alias_count": int(snap.alias_count or 0) if snap else 0,
        "built_at": snap.created_at.isoformat() if snap and snap.created_at else None,
        "total_entities": total_entities,
        "total_aliases": total_aliases,
        "by_status": by_status,
        "schema_snapshot_id": latest_schema_id(),
    }


def build_lexicon(promote: bool = True) -> dict:
    """执行一次词典构建（与 `tools/cold_start.py` 同一入口）。

    同步执行：300 条量级约 1~3 秒，页面等得起。库再大也只是十几秒，
    比"提交任务 + 轮询"简单得多，且前端能一次拿到完整结果。
    """
    from lexicon.build import BuildBusy, BuildError
    from lexicon.build import build_lexicon as run_build

    try:
        return run_build(promote=promote, operator="web", reason="页面构建").to_dict()
    except BuildBusy as exc:
        raise BusyError(str(exc)) from exc
    except BuildError as exc:
        raise BadRequestError(str(exc)) from exc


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


def traces(
    limit: int = 20, channels: list[str] | None = None, has_qid: bool | None = None
) -> list[dict]:
    from engine.trace import recent_traces

    return recent_traces(limit, channels, has_qid)


# --------------------------------------------------------------------------
# S11 测试台（单次链路诊断）
# --------------------------------------------------------------------------
def eval_diagnose(question: str, use_vector: bool = True) -> dict:
    """跑一次完整链路并返回结构化诊断。

    ⚠️ 这里会**真实调一次模型**，耗时按一次问答算（10~30 秒），不能当轻量接口用。
    题库与按题判定已移出测试台 —— 那是回归流水线的事，页面只负责"跑通没有"。
    """
    from engine.diagnosis import diagnose

    return diagnose(question, use_vector=use_vector)
