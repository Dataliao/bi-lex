"""词典构建：把"画像事实"变成"可检索的词典快照"。

五步必须按这个顺序，每一步都对应一个踩过的坑：

1. `bootstrap_from_profile` —— 画像里的列/取值/关系灌成 candidate 条目；
2. `promote_all` —— candidate → validating → active（走状态机，不直写库）；
   candidate 不在 `RETRIEVABLE` 里，不放行就永远进不了检索；
3. `load_alias_seed` —— 灌业务别名（江浙沪 → 华东）；
4. `align_alias_status` —— 别名状态跟随实体；种子直接 insert 时默认是 candidate，
   不跑这一步别名就是"库里有、检索里没有"；
5. `build_snapshot` —— 物化成不可变快照并原子切换指针。
   ⚠️ 快照内容是**冻结 JSON**，读侧不会回查 `lex_entity`/`lex_alias`，
   所以前四步改完不重建快照，等于什么都没发生。

为什么加锁：构建要几秒到几十秒，页面上连点两下会并发跑两遍状态迁移
（版本历史被灌两遍、审计重复）。锁是进程内的，多 worker 部署时各自持锁 ——
本模块只服务单进程的工具页面，够用；真要上多 worker 得换库级锁。
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select

from db.models import Alias, Entry
from db.session import system_session
from lexicon.alias_seed import align_alias_status, load_alias_seed
from lexicon.bootstrap import bootstrap_from_profile
from lexicon.rules_seed import load_rule_seed
from lexicon.store import build_snapshot, promote_all
from telemetry.logger import get_logger

log = get_logger(__name__)

_lock = threading.Lock()


class BuildError(RuntimeError):
    """构建前置条件不满足（没有画像、词典写入失败等）。"""


class BuildBusy(RuntimeError):
    """已经有一次构建在跑。前端应当禁用按钮，这里是最后一道防并发。"""


@dataclass
class BuildReport:
    schema_snapshot_id: int
    snapshot_id: int
    entity_count: int
    created: int
    promoted: int
    aliases_added: int
    alias_fixed: int
    duration_ms: int
    promote_requested: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_snapshot_id": self.schema_snapshot_id,
            "snapshot_id": self.snapshot_id,
            "entity_count": self.entity_count,
            "created": self.created,
            "promoted": self.promoted,
            "aliases_added": self.aliases_added,
            "alias_fixed": self.alias_fixed,
            "duration_ms": self.duration_ms,
            "promote_requested": self.promote_requested,
        }


def _row_counts() -> tuple[int, int]:
    with system_session() as s:
        entities = s.scalar(select(func.count()).select_from(Entry)) or 0
        aliases = s.scalar(select(func.count()).select_from(Alias)) or 0
        return int(entities), int(aliases)


def build_lexicon(
    *,
    promote: bool = True,
    operator: str = "web",
    reason: str = "页面手动构建",
) -> BuildReport:
    """执行一次构建。幂等：没有新事实时只重建快照（内容不变则复用）。"""
    from profile.service import latest_schema_id

    schema_id = latest_schema_id()
    if schema_id is None:
        raise BuildError("还没有画像快照：先跑冷启动画像（启动服务会自动采，或执行 tools/cli.py profile run）")

    if not _lock.acquire(blocking=False):
        raise BuildBusy("词典正在构建中，请等当前这次结束")

    started = time.monotonic()
    try:
        log.info("词典构建开始：画像 snapshot={} 放行={} 发起方={}", schema_id, promote, operator)
        entities_before, aliases_before = _row_counts()

        bootstrap_from_profile(schema_id)
        # 口径规则必须排在 `promote_all` 之前：它给已有条目补 usage_rule，
        # 补完一起走状态机，才能保证"进了快照的规则一定是放行过的"。
        # 别名在这里只是 candidate，随后的 `align_alias_status` 会跟着父条目一起放行。
        rules_added = load_rule_seed()
        promoted = promote_all(reason=reason) if promote else 0
        aliases_added = load_alias_seed()
        alias_fixed = align_alias_status()
        bundle = build_snapshot(created_by=operator, note=reason or "页面构建")

        entities_after, _ = _row_counts()
        report = BuildReport(
            schema_snapshot_id=schema_id,
            snapshot_id=bundle.snapshot_id,
            entity_count=bundle.entity_count,
            created=max(entities_after - entities_before, 0),
            promoted=promoted,
            aliases_added=aliases_added,
            alias_fixed=alias_fixed,
            duration_ms=int((time.monotonic() - started) * 1000),
            promote_requested=promote,
        )
        log.info(
            "词典构建完成：快照={} 条目={} 新建={} 放行={} 规则+{} 别名+{} 别名修正={} 耗时={}ms",
            report.snapshot_id,
            report.entity_count,
            report.created,
            report.promoted,
            rules_added,
            report.aliases_added,
            report.alias_fixed,
            report.duration_ms,
        )
        if not promote and bundle.entity_count == 0:
            log.warning("本次未放行，快照为空 —— 检索仍拿不到条目（候选需人工审核后放行）")
        return report
    finally:
        _lock.release()
