"""双路径的 deterministic 支路（D9）：命中"已确认 SQL"就不调模型。

为什么要有这条路：同一批高频问题每天都问一遍，每次都让模型重写一遍，
既贵又不稳（同一句话两次生成的别名、JOIN 策略都可能不同）。
一旦某条 SQL 被人工确认过，就应该**原样复用**。

数据从哪来：`lex_entity(entity_type='metric')` 的 `meta['sql_template']`。
S7 阶段一条都没有 —— 它们由 S8 的变更集产生（候选 → 回放 → 签署）。
🔴 绝不能把 `gold_question` 里的金标准 SQL 灌进来：那是评测集，
   灌进在线路径 = 数据泄漏，34 题的准确率立刻变成假数字。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from engine.normalize import normalize_question, question_hash
from lexicon.store import SnapshotBundle
from telemetry.logger import get_logger

log = get_logger(__name__)

_INDEX_CACHE: dict[tuple[int, str], dict[str, dict[str, Any]]] = {}


@dataclass
class FixedHit:
    metric_name: str
    sql: str
    entity_id: int
    snapshot_id: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "metric": self.metric_name, "sql": self.sql,
            "entity_id": self.entity_id, "snapshot_id": self.snapshot_id,
        }


def _index(bundle: SnapshotBundle) -> dict[str, dict[str, Any]]:
    """按快照缓存：key 是问题指纹，值是 metric 条目。换快照自动换索引。"""
    key = (bundle.snapshot_id, bundle.content_hash)
    cached = _INDEX_CACHE.get(key)
    if cached is not None:
        return cached

    index: dict[str, dict[str, Any]] = {}
    for item in bundle.metrics:
        meta = item.get("meta") or {}
        if not meta.get("sql_template"):
            continue
        fingerprint = meta.get("question_hash")
        if not fingerprint:
            pattern = meta.get("question_pattern")
            if not pattern:
                continue
            # 允许存原句，比对时再归一化 —— 录入的人不该被迫先算哈希
            fingerprint = question_hash(str(pattern))
        index[fingerprint] = item

    _INDEX_CACHE[key] = index
    return index


def lookup(
    question: str, bundle: SnapshotBundle | None, *, time_range: Any | None = None
) -> FixedHit | None:
    """命中返回 FixedHit，否则 None。**不做模糊匹配** —— 差一个字就必须重新生成。"""
    if bundle is None or not bundle.metrics:
        return None

    item = _index(bundle).get(question_hash(question))
    if item is None:
        return None

    meta = item.get("meta") or {}
    sql = str(meta["sql_template"])
    if time_range is not None:
        sql = (
            sql.replace("{{start}}", time_range.start.isoformat())
            .replace("{{end}}", time_range.end.isoformat())
        )
    if "{{" in sql:
        log.warning("确定性模板含未替换占位符，放弃复用：{}", item.get("name"))
        return None

    log.info("确定性命中 metric={} snapshot={}", item.get("name"), bundle.snapshot_id)
    return FixedHit(
        metric_name=str(item.get("name")), sql=sql,
        entity_id=int(item["id"]), snapshot_id=bundle.snapshot_id,
    )


def register_metric(
    *,
    name: str,
    question_pattern: str,
    sql_template: str,
    table_name: str | None = None,
    operator: str = "dev",
) -> int:
    """登记一条已确认 SQL（S8 的正规入口是变更集，这里给开发期用）。

    写成 `entity_type='metric'`，走 `upsert_entity`，因此版本/审计齐全。
    状态故意停在 `candidate`：**没有任何路径能一步进 active**。
    """
    from lexicon.store import upsert_entity
    from db.session import system_session

    with system_session() as s:
        entity, _ = upsert_entity(
            s,
            entity_type="metric",
            name=name,
            table_name=table_name,
            meta={
                "sql_template": sql_template,
                "question_pattern": normalize_question(question_pattern),
                "question_hash": question_hash(question_pattern),
            },
            source=operator,
            status="candidate",
        )
        return entity.id


def clear_cache() -> None:
    _INDEX_CACHE.clear()
