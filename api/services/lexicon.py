"""词典用例：状态查询 + 构建。

这一层存在的理由：**空词典是静默失败**。服务能起来、问题能提交，但召回为空，
生成只能靠 schema 硬猜，结果看着"像模型笨"。所以状态接口要把"构建过没放行"
（candidate 多、active 为 0）也如实说出来，页面才有机会提示。
"""

from __future__ import annotations

from typing import Any

from db.session import system_session
from telemetry.logger import get_logger

log = get_logger(__name__)


class BusyError(RuntimeError):
    """已有一次构建在跑 —— 路由层映射成 409，前端据此禁用按钮。"""


class BadRequestError(RuntimeError):
    """前置条件不满足（例如还没有画像快照）—— 路由层映射成 400。"""


def lexicon_snapshot_id() -> int | None:
    """词典快照指针。为空就说明检索层没有可用条目 —— 启动日志要把它说清楚。"""
    from lexicon.store import current_snapshot_id

    try:
        return current_snapshot_id()
    except Exception as exc:  # noqa: BLE001  词典读不到不该挡住启动，健康检查会如实报
        log.debug("读取词典快照指针失败：{}", type(exc).__name__)
        return None


def lexicon_status() -> dict[str, Any]:
    """词典现状：指针 / 快照条目数 / 库内状态分布 / 画像快照 id。

    页面靠 `ready` 判断要不要把「构建词典」按钮亮出来；
    `by_status` 用来看"构建了但没放行"（candidate 很多、active 为 0）。
    """
    from sqlalchemy import func, select

    from db.models import Alias, Entry, Release
    from lexicon.store import current_snapshot_id
    from profile.service import latest_schema_id

    with system_session() as s:
        snapshot_id = current_snapshot_id()
        snap = s.get(Release, snapshot_id) if snapshot_id else None
        by_status = {
            str(status): int(count)
            for status, count in s.execute(
                select(Entry.status, func.count()).group_by(Entry.status)
            ).all()
        }
        total_entities = int(s.scalar(select(func.count()).select_from(Entry)) or 0)
        total_aliases = int(s.scalar(select(func.count()).select_from(Alias)) or 0)

    return {
        "snapshot_id": snapshot_id,
        "ready": snapshot_id is not None,
        "entity_count": int(snap.entry_count or 0) if snap else 0,
        "alias_count": int(snap.alias_count or 0) if snap else 0,
        "built_at": snap.created_at.isoformat() if snap and snap.created_at else None,
        "total_entities": total_entities,
        "total_aliases": total_aliases,
        "by_status": by_status,
        "schema_snapshot_id": latest_schema_id(),
    }


def build_lexicon(promote: bool = True) -> dict:
    """执行一次词典构建（与 `tools/cli.py lexicon bootstrap` 同一入口）。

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
