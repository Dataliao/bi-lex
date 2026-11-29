"""冷启动画像：系统库刚建好时自动跑一次画像，让问答链路有 schema 上下文。

为什么放在启动阶段：
`engine.pipeline` 第一步就是 `get_schema()`，一张快照都没有时它抛
`LookupError: 还没有任何画像快照，先跑一次 profile`。
表建好了、服务也起来了，但每一句提问都死在第一步 —— 这个报错和"代码有 bug"长得一模一样，
实际只是"库是空的"。

为什么只在**一张快照都没有**时才跑：
画像要扫业务库元数据、逐列算 distinct / 枚举值，大库是分钟级。
"结构变了要不要重采"是人的判断（迁移完主动跑 `tools/cli.py profile run`），
不该变成每次重启都付一次的启动成本。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from config.settings import settings
from db.models import ProfSnapshot
from db.session import system_session
from telemetry.logger import get_logger

log = get_logger(__name__)


class ColdStartError(RuntimeError):
    """冷启动画像失败。带原因抛给启动流程，不留下"表有了但问不了"的半成品状态。"""


@dataclass
class ColdStartReport:
    """冷启动画像结果。`skipped=True` 表示已有快照（或开关关闭），未执行采集。"""

    enabled: bool
    skipped: bool
    source: str
    snapshot_id: int | None = None
    tables: int = 0
    columns: int = 0
    relations_total: int = 0
    relations_passed: int = 0
    quality: float | None = None
    reused: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "skipped": self.skipped,
            "source": self.source,
            "snapshot_id": self.snapshot_id,
            "tables": self.tables,
            "columns": self.columns,
            "relations_total": self.relations_total,
            "relations_passed": self.relations_passed,
            "quality": self.quality,
            "reused": self.reused,
        }


def _source_label() -> str:
    """数据源名用库名（`prof_source.name` 只是给人看的标签，库名不会撒谎）。"""
    return settings.business_db_name or settings.db_identity()


def _latest_snapshot_id() -> int | None:
    from profile.service import latest_schema_id

    return latest_schema_id()


def _foreign_snapshots() -> list[str]:
    """只用于日志：别的库留下的快照。查询失败不该挡住冷启动。"""
    from profile.service import foreign_snapshot_identities

    try:
        return foreign_snapshot_identities()
    except Exception as exc:  # noqa: BLE001
        log.debug("读取异库快照身份失败：{}", type(exc).__name__)
        return []


def _run_profile():
    from profile.collector import run_profile

    return run_profile(_source_label())


def _snapshot_counts(snapshot_id: int) -> tuple[int, int]:
    """已有快照时只报规模，不重采 —— 这两列在快照表上就有，不必解 JSON。"""
    try:
        with system_session() as s:
            snap = s.get(ProfSnapshot, snapshot_id)
            if snap is None:
                return 0, 0
            return snap.table_count or 0, snap.column_count or 0
    except Exception as exc:  # noqa: BLE001  读不到不该挡住启动，但必须叫出来
        # 这里曾经 `debug` 级别吞过一次真实故障：类名写错（`SchemaSnapshot`）导致
        # "表=0 列=0" 这种假数字被当成正常输出印到启动日志里。
        log.warning("读取画像快照规模失败：{}: {}", type(exc).__name__, exc)
        return 0, 0


def ensure_profile(
    *,
    run: Callable[[], Any] | None = None,
    latest: Callable[[], int | None] | None = None,
    force: bool = False,
) -> ColdStartReport:
    """没有画像时跑一次；已有画像直接跳过。

    - `run` / `latest`：注入点（测试用），不传则走真实采集与真实查库。
    - `force=True`：已有画像也重采（手工排查时用，启动流程不会传）。
    """
    source = _source_label()

    if not settings.profile_auto_init:
        log.info("冷启动画像已关闭（PROFILE_AUTO_INIT=false），跳过")
        return ColdStartReport(enabled=False, skipped=True, source=source)

    existing = (latest or _latest_snapshot_id)()
    if existing and not force:
        tables, columns = _snapshot_counts(existing)
        log.info(
            "画像已存在：snapshot={}（表={} 列={}），冷启动画像跳过",
            existing,
            tables,
            columns,
        )
        return ColdStartReport(
            enabled=True,
            skipped=True,
            source=source,
            snapshot_id=existing,
            tables=tables,
            columns=columns,
        )

    log.info("画像为空，开始冷启动画像：源={}", source)
    foreign = _foreign_snapshots()
    if foreign:
        log.info(
            "系统库里另有 {} 个库的画像快照（{}），不属于当前执行库，本次不复用",
            len(foreign),
            ", ".join(foreign),
        )
    if not settings.secret_key.get_secret_value():
        # 画像第一步会把连接串密文写进 data_source。没有固定密钥就等于写了一条
        # 重启后解不开的记录 —— 只有 load_uri（迁移/校验脚本）会踩到，所以只告警不拦。
        log.warning(
            "SECRET_KEY 未配置：data_source 的连接串将用进程内随机密钥加密，"
            "重启后 load_uri 会解密失败。正式环境请在 .env 里固定 SECRET_KEY"
        )
    try:
        result = (run or _run_profile)()
    except Exception as exc:  # noqa: BLE001
        log.error("冷启动画像失败：{}: {}", type(exc).__name__, exc)
        raise ColdStartError(
            f"冷启动画像失败（{source}）：{type(exc).__name__}: {exc}"
        ) from exc

    stats = getattr(result, "stats", None) or {}
    rel = stats.get("relations") if isinstance(stats, dict) else None
    rel = rel if isinstance(rel, dict) else {}
    tables = stats.get("tables") or getattr(result, "table_count", 0)
    columns = stats.get("columns") or getattr(result, "column_count", 0)
    quality = stats.get("quality_score")
    snapshot_id = getattr(result, "snapshot_id", None)

    if not tables:
        log.warning("冷启动画像完成，但业务库没有可用表：源={}（检查 MYSQL_DATABASE 是否指向对的库）", source)

    log.info(
        "冷启动画像完成：snapshot={} 表={} 列={} 关系通过 {}/{} 质量={} 复用={}",
        snapshot_id,
        tables,
        columns,
        rel.get("pass", 0),
        rel.get("total", 0),
        quality,
        getattr(result, "reused", False),
    )

    return ColdStartReport(
        enabled=True,
        skipped=False,
        source=source,
        snapshot_id=snapshot_id,
        tables=int(tables or 0),
        columns=int(columns or 0),
        relations_total=int(rel.get("total", 0) or 0),
        relations_passed=int(rel.get("pass", 0) or 0),
        quality=quality,
        reused=bool(getattr(result, "reused", False)),
    )
