"""词典冷启动：把画像事实转成条目（S2 一次，S4 换成 LLM 产出）。

为什么不直接让模型生成词典：冷启动阶段先把"事实"灌进去，能立刻验证链路是否贯通；
生成质量的优化放到 S4，那时才需要对照 34 题看它到底有没有用（C2：规则层不能靠数据层替代）。

本模块只做**可核验的事实搬运**，不做推断：
- 列注释 → `biz_desc`（事实型）。注释里那句"仅统计已付款订单"这类口径话术**不进** `usage_rule`，
  宁可先空着 —— 旧系统就是在这里净 −5 的（C1）。
"""

from __future__ import annotations

from typing import Any

from db.models import ColumnProfile, EnumProfile, SchemaSnapshot, RelationCandidate
from db.session import system_session
from db.models import LexEvidence
from lexicon.store import (
    SnapshotBundle,
    add_alias,
    add_evidence,
    build_snapshot,
    upsert_entity,
)
from telemetry.logger import get_logger

log = get_logger(__name__)


def bootstrap_from_profile(snapshot_id: int) -> SnapshotBundle:
    """把某个画像快照灌成词典条目，然后生成词典快照。幂等：重复跑不会产生重复条目。"""
    with system_session() as s:
        schema = s.get(SchemaSnapshot, snapshot_id)
        if schema is None:
            raise ValueError(f"画像快照不存在：{snapshot_id}")

        columns = s.query(ColumnProfile).filter_by(schema_snapshot_id=snapshot_id).all()
        enums = s.query(EnumProfile).filter_by(schema_snapshot_id=snapshot_id).all()
        relations = s.query(RelationCandidate).filter_by(schema_snapshot_id=snapshot_id).all()

        created = updated = 0
        for col in columns:
            entity, is_new = upsert_entity(
                s,
                entity_type="term",
                name=f"{col.table_name}.{col.column_name}",
                table_name=col.table_name,
                column_name=col.column_name,
                biz_desc=_clean_comment(_column_comment(schema.content, col.table_name, col.column_name)),
                source="profile",
                confidence=1.0,
            )
            created += int(is_new)
            updated += int(not is_new)

            add_alias(s, entity.id, col.column_name, alias_type="term")
            if is_new or _evidence_changed(s, entity.id, _fact_claim(col)):
                add_evidence(
                    s, entity.id,
                    kind="schema_fact",
                    claim=_fact_claim(col),
                    support={
                        "null_rate": float(col.null_rate) if col.null_rate is not None else None,
                        "distinct": col.distinct_count,
                        "samples": col.sample_values or [],
                        "semantic_type": col.semantic_type,
                    },
                    source={"type": "profile", "snapshot_id": snapshot_id,
                            "table": col.table_name, "column": col.column_name},
                    confidence=_confidence(col),
                )

        for enum in enums:
            entity, is_new = upsert_entity(
                s,
                entity_type="value",
                name=f"{enum.table_name}.{enum.column_name}={enum.value}",
                table_name=enum.table_name,
                column_name=enum.column_name,
                biz_desc=enum.label or "",
                meta={"value": enum.value, "freq": enum.freq,
                      "ratio": float(enum.ratio) if enum.ratio is not None else None},
                source="profile",
                confidence=1.0,
            )
            created += int(is_new)
            updated += int(not is_new)
            if is_new:
                add_alias(s, entity.id, enum.value, alias_type="value")
                if enum.label:
                    add_alias(s, entity.id, enum.label, alias_type="value")
                add_evidence(
                    s, entity.id,
                    kind="enum_fact",
                    claim=f"{enum.table_name}.{enum.column_name} 的取值 {enum.value} 出现 {enum.freq} 次",
                    support={"freq": enum.freq,
                             "ratio": float(enum.ratio) if enum.ratio is not None else None},
                    source={"type": "profile", "snapshot_id": snapshot_id},
                )

        for rel in relations:
            entity, is_new = upsert_entity(
                s,
                entity_type="relation",
                name=f"{rel.child_table}.{rel.child_column}->{rel.parent_table}.{rel.parent_column}",
                table_name=rel.child_table,
                column_name=rel.child_column,
                biz_desc=rel.reason or "",
                meta={
                    "child": [rel.child_table, rel.child_column],
                    "parent": [rel.parent_table, rel.parent_column],
                    "kind": rel.kind,
                },
                source="profile",
                confidence=float(rel.confidence) if rel.confidence is not None else 1.0,
            )
            created += int(is_new)
            updated += int(not is_new)

    log.info("冷启动：新建 {} 条 / 命中 {} 条", created, updated)
    return build_snapshot(created_by="bootstrap", note=f"from profile snapshot {snapshot_id}")


def _column_comment(content: dict[str, Any], table: str, column: str) -> str:
    for t in content.get("tables", []):
        if t.get("name") != table:
            continue
        for c in t.get("columns", []):
            if c.get("name") == column:
                return c.get("comment") or ""
    return ""


def _clean_comment(comment: str) -> str | None:
    text = (comment or "").strip()
    return text or None


def _fact_claim(col: ColumnProfile) -> str:
    """事实型断言。**每个数字都必须能在 support 里找到**（S4 验收①的扫描对象）。"""
    bits = [f"{col.table_name}.{col.column_name} 类型 {col.data_type}"]
    if col.semantic_type:
        bits.append(f"语义类型 {col.semantic_type}")
    if col.null_rate is not None:
        bits.append(f"空值率 {float(col.null_rate):.2%}")
    if col.distinct_count is not None:
        bits.append(f"去重值 {col.distinct_count} 个")
    return "，".join(bits)


def _evidence_changed(session, entity_id: int, claim: str) -> bool:
    """同一 kind 的最近一条断言语义相同就不重复写 —— 重跑不该把版本历史灌满。"""
    latest = (
        session.query(LexEvidence)
        .filter_by(entity_id=entity_id, kind="schema_fact")
        .order_by(LexEvidence.seq.desc())
        .first()
    )
    return latest is None or latest.claim != claim


def _confidence(col: ColumnProfile) -> float:
    """画像阶段算好的置信度（乘积式），存在 naming_features 里，这里只取出来。"""
    features = col.naming_features or {}
    value = features.get("confidence")
    return float(value) if isinstance(value, (int, float)) else 1.0
