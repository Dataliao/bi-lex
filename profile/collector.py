"""L1 采集 + L2 事实（S3/S4）。

采集侧只做四件事：结构、统计、语义类型与命名特征、关系候选。
**采集阶段不写业务库**，全部是 `select`；样例值在采集时即脱敏（`sensitive_rule`）。

幂等是硬要求：同一个不变的库连跑两次，`content_hash` 必须相同。
因此所有"看起来随机"的地方都被钉死了 —— 样例值 `order by`、枚举并列按值排序、
空值率四舍五入到 6 位。否则每跑一次都会多一个快照，"内容没变"这件事就无从判断。
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import text

from db.models import (
    ColumnProfile,
    DataSource,
    EnumProfile,
    ProfileRun,
    RelationCandidate,
    SchemaSnapshot,
    SensitiveRule,
)
from db.session import readonly_business_conn, system_session
from profile.relations import RelationEdge, infer_relations, summarize
from profile.semantics import classify_semantic_type, column_confidence, naming_features
from telemetry.logger import get_logger

log = get_logger(__name__)

ENUM_MAX_DISTINCT = 20
SAMPLE_SIZE = 5

# 采集期脱敏：命中即样例值打码。宁可多脱，不可漏脱。
SENSITIVE_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"(phone|mobile|tel)", "mask"),
    (r"(email|mail)", "mask"),
    (r"(id_card|idcard|identity|passport)", "hash"),
    (r"(password|passwd|pwd|secret|token)", "exclude"),
    (r"(address|addr)", "mask"),
    (r"(bank|card_no|account_no)", "hash"),
)


@dataclass
class ColumnFact:
    table: str
    name: str
    data_type: str
    column_type: str
    nullable: bool
    default: str | None
    comment: str
    position: int
    is_primary_key: bool = False
    is_foreign_key: bool = False
    null_rate: float | None = None
    distinct_count: int | None = None
    min_value: str | None = None
    max_value: str | None = None
    samples: list[str] = field(default_factory=list)
    enum_values: list[tuple[str, int]] = field(default_factory=list)
    sensitive: str | None = None
    semantic_type: str = "text"
    features: dict[str, Any] = field(default_factory=dict)
    confidence: float = 1.0


@dataclass
class TableFact:
    name: str
    comment: str
    engine: str
    collation: str
    row_count: int = 0
    columns: list[ColumnFact] = field(default_factory=list)
    primary_key: list[str] = field(default_factory=list)
    foreign_keys: list[dict[str, str]] = field(default_factory=list)
    indexes: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class ProfileResult:
    snapshot_id: int
    profile_run_id: int
    reused: bool
    tables: list[TableFact]
    relations: list[RelationEdge]
    stats: dict[str, Any]

    @property
    def table_count(self) -> int:
        return len(self.tables)

    @property
    def column_count(self) -> int:
        return sum(len(t.columns) for t in self.tables)


# --------------------------------------------------------------------------
# 采集
# --------------------------------------------------------------------------
def _collect_meta(conn) -> dict[str, TableFact]:
    db = conn.engine.url.database
    tables: dict[str, TableFact] = {}

    for name, comment, engine, collation in conn.execute(
        text(
            """select TABLE_NAME, coalesce(TABLE_COMMENT,''), coalesce(ENGINE,''), coalesce(TABLE_COLLATION,'')
               from information_schema.TABLES
               where TABLE_SCHEMA = :db and TABLE_TYPE = 'BASE TABLE'
               order by TABLE_NAME"""
        ),
        {"db": db},
    ).all():
        tables[name] = TableFact(name=name, comment=comment, engine=engine, collation=collation)

    for tname, cname, dtype, ctype, nullable, default, comment, pos in conn.execute(
        text(
            """select TABLE_NAME, COLUMN_NAME, DATA_TYPE, COLUMN_TYPE, IS_NULLABLE,
                      COLUMN_DEFAULT, coalesce(COLUMN_COMMENT,''), ORDINAL_POSITION
               from information_schema.COLUMNS
               where TABLE_SCHEMA = :db
               order by TABLE_NAME, ORDINAL_POSITION"""
        ),
        {"db": db},
    ).all():
        if tname in tables:
            tables[tname].columns.append(
                ColumnFact(
                    table=tname, name=cname, data_type=dtype, column_type=ctype,
                    nullable=(nullable == "YES"), default=default, comment=comment, position=pos,
                )
            )

    fk_map: dict[str, list[dict[str, str]]] = defaultdict(list)
    pk_map: dict[str, list[str]] = defaultdict(list)
    for tname, cname, cname2, parent_t, parent_c in conn.execute(
        text(
            """select TABLE_NAME, COLUMN_NAME, CONSTRAINT_NAME, REFERENCED_TABLE_NAME,
                      REFERENCED_COLUMN_NAME
               from information_schema.KEY_COLUMN_USAGE
               where TABLE_SCHEMA = :db and REFERENCED_TABLE_NAME is not null
               order by TABLE_NAME, ORDINAL_POSITION"""
        ),
        {"db": db},
    ).all():
        fk_map[tname].append(
            {"column": cname, "ref_table": parent_t, "ref_column": parent_c, "name": cname2}
        )

    idx_map: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    for tname, cname, iname, seq, non_unique in conn.execute(
        text(
            """select TABLE_NAME, COLUMN_NAME, INDEX_NAME, SEQ_IN_INDEX, NON_UNIQUE
               from information_schema.STATISTICS
               where TABLE_SCHEMA = :db
               order by TABLE_NAME, INDEX_NAME, SEQ_IN_INDEX"""
        ),
        {"db": db},
    ).all():
        if iname == "PRIMARY":
            pk_map[tname].append(cname)
        idx_map[tname].setdefault(iname, {"name": iname, "unique": non_unique == 0, "columns": []})
        idx_map[tname][iname]["columns"].append(cname)

    for tname, t in tables.items():
        t.foreign_keys = fk_map.get(tname, [])
        t.primary_key = pk_map.get(tname, [])
        t.indexes = list(idx_map.get(tname, {}).values())
    return tables


def _sensitive_rule(table: str, column: str) -> str | None:
    for pattern, action in SENSITIVE_PATTERNS:
        if re.search(pattern, f"{table}.{column}", re.IGNORECASE):
            return action
    return None


def _mask(value: str, action: str) -> str:
    if action == "exclude":
        return "<excluded>"
    if action == "hash":
        return hashlib.sha256(value.encode()).hexdigest()[:12]
    return value[:2] + "*" * max(len(value) - 2, 2)


def _s(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, bytes):
        return value.hex()[:32]
    return str(value)[:120]


def _collect_stats(conn, tables: dict[str, TableFact]) -> None:
    for tname, table in tables.items():
        try:
            table.row_count = int(conn.execute(text(f"select count(*) from `{tname}`")).scalar_one())
        except Exception as exc:  # noqa: BLE001
            log.warning("行数统计失败 {}: {}", tname, type(exc).__name__)
            continue

        for col in table.columns:
            col.sensitive = _sensitive_rule(tname, col.name)
            expr = f"`{col.name}`"
            try:
                null_rate, distinct_count = conn.execute(
                    text(
                        f"""select
                              sum(case when {expr} is null then 1 else 0 end) / nullif(count(*),0),
                              count(distinct {expr})
                            from `{tname}`"""
                    )
                ).one()
            except Exception as exc:  # noqa: BLE001
                log.warning("列统计失败 {}.{}: {}", tname, col.name, type(exc).__name__)
                continue

            col.null_rate = round(float(null_rate), 6) if null_rate is not None else None
            col.distinct_count = int(distinct_count or 0)

            if col.sensitive == "exclude":
                continue

            if col.data_type in {
                "int", "bigint", "smallint", "tinyint", "decimal", "float", "double",
            }:
                lo, hi = conn.execute(text(f"select min({expr}), max({expr}) from `{tname}`")).one()
                col.min_value, col.max_value = _s(lo), _s(hi)

            if 0 < col.distinct_count <= ENUM_MAX_DISTINCT:
                # 并列按值升序，保证两次采集的枚举顺序完全一致（幂等的前提）
                rows = conn.execute(
                    text(
                        f"""select {expr} as v, count(*) as c
                            from `{tname}` where {expr} is not null
                            group by {expr} order by c desc, v asc limit :n"""
                    ),
                    {"n": col.distinct_count},
                ).all()
                col.enum_values = [(str(v), int(c)) for v, c in rows]
                col.samples = [_s(v) for v, _ in rows[:SAMPLE_SIZE]]
            else:
                rows = conn.execute(
                    text(
                        f"select distinct {expr} from `{tname}` "
                        f"where {expr} is not null order by {expr} limit :n"
                    ),
                    {"n": SAMPLE_SIZE},
                ).all()
                col.samples = [_s(r[0]) for r in rows]

            if col.sensitive:
                col.samples = [_mask(v, col.sensitive) for v in col.samples]


def _derive_semantics(tables: dict[str, TableFact]) -> None:
    for table in tables.values():
        for col in table.columns:
            col.is_primary_key = col.name in table.primary_key
            col.is_foreign_key = any(fk["column"] == col.name for fk in table.foreign_keys)
            col.semantic_type = classify_semantic_type(
                column=col.name,
                data_type=col.data_type,
                distinct_count=col.distinct_count,
                is_primary_key=col.is_primary_key,
                is_foreign_key=col.is_foreign_key,
                comment=col.comment,
            )
            col.features = naming_features(col.name)
            col.confidence = column_confidence(
                semantic_type=col.semantic_type,
                data_type=col.data_type,
                null_rate=col.null_rate,
                distinct_count=col.distinct_count,
                has_comment=bool(col.comment),
                has_samples=bool(col.samples),
                f_base=1.0 if col.is_primary_key or col.is_foreign_key else 0.9,
            )
            col.features["confidence"] = col.confidence


def _quality_score(tables: dict[str, TableFact]) -> float:
    """画像质量分：注释覆盖率、枚举覆盖率、统计完整率三项均值。"""
    columns = [c for t in tables.values() for c in t.columns]
    if not columns:
        return 0.0
    commented = sum(1 for c in columns if c.comment) / len(columns)
    stats_ready = sum(1 for c in columns if c.null_rate is not None) / len(columns)
    enums = [c for c in columns if c.semantic_type == "enum"]
    enum_cov = (sum(1 for c in enums if c.enum_values) / len(enums)) if enums else 1.0
    return round((commented + stats_ready + enum_cov) / 3, 4)


# --------------------------------------------------------------------------
# 落库
# --------------------------------------------------------------------------
def run_profile(name: str = "business_v2") -> ProfileResult:
    from config.settings import settings
    from profile.source import ensure_source

    identity = settings.db_identity()
    ensure_source(name)

    with readonly_business_conn() as conn:
        tables = _collect_meta(conn)
        _collect_stats(conn, tables)
        relations = infer_relations(conn, tables)

    _derive_semantics(tables)

    content = _build_content(identity, tables, relations)
    content_hash = hashlib.sha256(
        json.dumps(content, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()

    rel_stats = summarize(relations)
    quality = _quality_score(tables)
    stats = {
        "tables": len(tables),
        "columns": sum(len(t.columns) for t in tables.values()),
        "relations": rel_stats,
        "quality_score": quality,
    }

    with system_session() as s:
        ds = s.query(DataSource).filter_by(db_identity=identity).one()
        run = ProfileRun(data_source_id=ds.id, status="running", stats=stats)
        s.add(run)
        s.flush()

        existing = (
            s.query(SchemaSnapshot).filter_by(content_hash=content_hash).one_or_none()
        )
        reused = existing is not None
        if reused:
            snap = existing
            log.info("结构未变化，复用快照 {}（不新增版本）", snap.id)
        else:
            snap = SchemaSnapshot(
                profile_run_id=run.id,
                content=content,
                content_hash=content_hash,
                table_count=len(tables),
                column_count=sum(len(t.columns) for t in tables.values()),
                fk_count=rel_stats.get("fk", 0),
            )
            s.add(snap)
            s.flush()
            _persist_facts(s, snap.id, tables, relations)

        run.status = "done"
        run.stats = {**stats, "reused": reused, "schema_hash": content_hash[:16]}
        snapshot_id, run_id = snap.id, run.id

    log.info(
        "画像完成 snapshot={} 表={} 列={} 关系={}(通过 {}/{}) 质量={} 复用={}",
        snapshot_id, stats["tables"], stats["columns"], rel_stats.get("total"),
        rel_stats.get("pass"), rel_stats.get("total"), quality, reused,
    )
    return ProfileResult(
        snapshot_id=snapshot_id, profile_run_id=run_id, reused=reused,
        tables=list(tables.values()), relations=relations, stats={**stats, "content_hash": content_hash},
    )


def _persist_facts(s, snapshot_id: int, tables, relations) -> None:
    for tname, table in tables.items():
        for col in table.columns:
            s.add(
                ColumnProfile(
                    schema_snapshot_id=snapshot_id, table_name=tname, column_name=col.name,
                    data_type=col.column_type, null_rate=col.null_rate,
                    distinct_count=col.distinct_count, min_value=col.min_value,
                    max_value=col.max_value, sample_values=col.samples,
                    semantic_type=col.semantic_type, naming_features=col.features,
                )
            )
            if col.enum_values:
                total = sum(c for _, c in col.enum_values) or 1
                for value, freq in col.enum_values:
                    s.add(
                        EnumProfile(
                            schema_snapshot_id=snapshot_id, table_name=tname,
                            column_name=col.name, value=value, freq=freq,
                            ratio=round(freq / total, 5),
                        )
                    )
            if col.sensitive:
                exists = (
                    s.query(SensitiveRule)
                    .filter_by(table_name=tname, column_name=col.name)
                    .one_or_none()
                )
                if exists is None:
                    s.add(SensitiveRule(table_name=tname, column_name=col.name, rule_type=col.sensitive))

    for edge in relations:
        s.add(RelationCandidate(schema_snapshot_id=snapshot_id, **edge.as_row()))


def _build_content(identity: str, tables, relations: list[RelationEdge]) -> dict[str, Any]:
    """快照内容：只放**结构 + 稳定事实**。

    不放样例值（会随数据刷新变化，破坏幂等）、不放时间戳。
    关系只放通过闸的边 —— 渲染层与检索层都从这里派生，保证只有一份关系来源。
    """
    passing = [e for e in relations if e.gate_result == "pass"]

    return {
        "db_identity": identity,
        "tables": [
            {
                "name": t.name,
                "comment": t.comment,
                "engine": t.engine,
                "collation": t.collation,
                "rows": t.row_count,
                "primary_key": t.primary_key,
                "columns": [
                    {
                        "name": c.name,
                        "type": c.column_type,
                        "comment": c.comment,
                        "nullable": c.nullable,
                        "null_rate": c.null_rate,
                        "distinct": c.distinct_count,
                        "semantic_type": c.semantic_type,
                    }
                    for c in t.columns
                ],
            }
            for t in tables.values()
        ],
        "relations": [
            {
                "child_table": e.child_table,
                "child_column": e.child_column,
                "parent_table": e.parent_table,
                "parent_column": e.parent_column,
                "kind": e.kind,
                "inclusion_rate": e.inclusion_rate,
                "uniqueness_rate": e.uniqueness_rate,
                "confidence": e.confidence,
            }
            for e in passing
        ],
    }
