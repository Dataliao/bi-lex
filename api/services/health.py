"""健康探针：/healthz 的取数 + 启动自检。

健康检查有一条硬要求：**表没建、库没连上都不能抛异常**。它是最先被访问的接口，
如果它自己 500，运维就失去了唯一能说明"到底哪一层坏了"的入口。
"""

from __future__ import annotations

from typing import Any

from config.settings import settings
from db.models import Release
from db.session import ping_both, system_session
from telemetry.logger import get_logger

log = get_logger(__name__)


def current_snapshot_id() -> int | None:
    """当前发布快照 id。表还没建、库还没连上都不能拖垮健康检查 —— 返回 None 即可。"""
    try:
        from sqlalchemy import select

        with system_session() as s:
            return s.execute(
                select(Release.id).where(Release.is_current.is_(True))
            ).scalar_one_or_none()
    except Exception as exc:  # noqa: BLE001
        log.debug("读取发布快照失败（表可能尚未创建）：{}", type(exc).__name__)
        return None


def get_health() -> dict[str, Any]:
    """一屏说清四件事：两个库通不通、身份指纹、模型配没配、词典快照是哪个。"""
    db_status = ping_both()
    return {
        "status": "ok" if all(v == "ok" for v in db_status.values()) else "degraded",
        "version": _version(),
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


def _version() -> str:
    """延迟读 `api.VERSION`：避免 `api/__init__` 与服务层互相导入。"""
    from api import VERSION

    return VERSION
