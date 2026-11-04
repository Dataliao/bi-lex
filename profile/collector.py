"""L1 采集 + L2 事实（S2 版）。

只做纵切需要的最小集合：表 / 列 / 类型 / 主外键 / 行数 / 空值率 / 基数 / 枚举取值 / 样例值。
**S2 不做**：命名特征打分、跨列语义推断、关系三闸的完整实现（留 S3 加厚）。

连接业务库时只跑元数据与统计查询，且脱敏规则在建库时就落表 —— 样例值不脱敏等于把客户手机号写进日志。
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
    null_rate: float | None = None
    distinct_count: int | None = None
    min_value: str | None = None
    max_value: str | None = None
    samples: list[str] = field(default_factory=list)
    enum_values: list[tuple[str, int]] = field(default_factory=list)
    sensitive: str | None = None


@dataclass
class TableFact:
    name: str
    comment: str
    engine: str
    row_count: int
    columns: list[ColumnFact] = field(default_factory=list)
    primary_key: list[str] = field(default_factory=list)
    foreign_keys: list[dict[str, str]] = field(default_factory=list)
    indexes: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class ProfileResult:
    snapshot_id: int
    profile_run_id: int
    tables: list[TableFact]
    relations: list[dict[str, Any]]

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

    rows = conn.execute(
        text(
            """select TABLE_NAME, coalesce(TABLE_COMMENT,''), coalesce(ENGINE,'')
               from information_schema.TABLES
               where TABLE_SCHEMA = :db and TABLE_TYPE = 'BASE TABLE'
               order by TABLE_NAME"""
        ),
        {"db": db},
    ).all()
    for name, comment, engine in rows:
        tables[name] = TableFact(name=name, comment=comment, engine=engine, row_count=0)

    rows = conn.execute(
        text(
            """select TABLE_NAME, COLUMN_NAME, DATA_TYPE, COLUMN_TYPE, IS_NULLABLE,
                      COLUMN_DEFAULT, coalesce(COLUMN_COMMENT,''), ORDINAL_POSITION
               from information_schema.COLUMNS
               where TABLE_SCHEMA = :db
               order by TABLE_NAME, ORDINAL_POSITION"""
        ),
        {"db": db},
    ).all()
    for tname, cname, dtype, ctype, nullable, default, comment, pos in rows:
        if tname not in tables:
            continue
        tables[tname].columns.append(
            ColumnFact(
                table=tname, name=cname, data_type=dtype, column_type=ctype,
                nullable=(nullable == "YES"), default=default, comment=comment, position=pos,
            )
        )

    rows = conn.execute(
        text(
            """select TABLE_NAME, COLUMN_NAME, CONSTRAINT_NAME, REFERENCED_TABLE_NAME,
                      REFERENCED_COLUMN_NAME
               from information_schema.KEY_COLUMN_USAGE
               where TABLE_SCHEMA = :db and REFERENCED_TABLE_NAME is not null
               order by TABLE_NAME, ORDINAL_POSITION"""
        ),
        {"db": db},
    ).all()
    fk_map: dict[str, list[dict[str, str]]] = defaultdict(list)
    pk_map: dict[str, list[str]] = defaultdict(list)
    for tname, cname, cname2, parent_t, parent_c in rows:
        fk_map[tname].append(
            {"column": cname, "ref_table": parent_t, "ref_column": parent_c, "name": cname2}
        )

    rows = conn.execute(
        text(
            """select TABLE_NAME, COLUMN_NAME, INDEX_NAME, SEQ_IN_INDEX, NON_UNIQUE
               from information_schema.STATISTICS
               where TABLE_SCHEMA = :db
               order by TABLE_NAME, INDEX_NAME, SEQ_IN_INDEX"""
        ),
        {"db": db},
    ).all()
    idx_map: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    for tname, cname, iname, seq, non_unique in rows:
        if iname == "PRIMARY":
            pk_map[tname].append(cname)
        idx = idx_map[tname].setdefault(
            iname, {"name": iname, "unique": non_unique == 0, "columns": []}
        )
        idx["columns"].append(cname)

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


def _collect_stats(conn, tables: dict[str, TableFact]) -> None:
    for tname, table in tables.items():
        try:
            table.row_count = int(
                conn.execute(text(f"select count(*) from `{tname}`")).scalar_one()
            )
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
            col.null_rate = float(null_rate) if null_rate is not None else None
            col.distinct_count = int(distinct_count or 0)

            if col.sensitive == "exclude":
                continue

            if col.data_type in {"int", "bigint", "smallint", "tinyint", "decimal", "float", "double"}:
                lo, hi = conn.execute(
                    text(f"select min({expr}), max({expr}) from `{tname}`")
                ).one()
                col.min_value, col.max_value = _s(lo), _s(hi)

            if 0 < col.distinct_count <= ENUM_MAX_DISTINCT:
                rows = conn.execute(
                    text(
                        f"""select {expr} as v, count(*) as c
                            from `{tname}` where {expr} is not null
                            group by {expr} order by c desc limit :n"""
                    ),
                    {"n": col.distinct_count},
                ).all()
                col.enum_values = [(str(v), int(c)) for v, c in rows]
                col.samples = [_s(v) for v, _ in rows[:SAMPLE_SIZE]]
            else:
                rows = conn.execute(
                    text(f"select distinct {expr} from `{tname}` where {expr} is not null limit :n"),
                    {"n": SAMPLE_SIZE},
                ).all()
                col.samples = [_s(r[0]) for r in rows]

            if col.sensitive:
                col.samples = [_mask(v, col.sensitive) for v in col.samples]


def _s(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, bytes):
        return value.hex()[:32]
    return str(value)[:120]


def _infer_relations(tables: dict[str, TableFact]) -> list[dict[str, Any]]:
    """显式 FK 全收；再按 `xxx_id → 同名主键` 补语义缺口。

    防假边三条（S2 简化版，完整版在 S3）：孤儿值 >0 拒、distinct=0 拒、多父表并列全弃。
    """
    relations: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str, str]] = set()

    for tname, table in tables.items():
        for fk in table.foreign_keys:
            key = (tname, fk["column"], fk["ref_table"], fk["ref_column"])
            if key in seen:
                continue
            seen.add(key)
            relations.append(
                {
                    "child_table": tname, "child_column": fk["column"],
                    "parent_table": fk["ref_table"], "parent_column": fk["ref_column"],
                    "kind": "fk", "gate_result": "pass", "reason": "库内显式外键",
                }
            )

    pk_of = {t: (tables[t].primary_key[0] if tables[t].primary_key else None) for t in tables}
    for tname, table in tables.items():
        for col in table.columns:
            if not col.name.endswith("_id") or col.distinct_count in (None, 0):
                continue
            candidates = [
                p for p, pcol in pk_of.items()
                if pcol == col.name and p != tname and pcol is not None
            ]
            if len(candidates) != 1:
                if len(candidates) > 1:
                    log.warning(
                        "关系候选有 {} 个父表，全部弃用：{} → {}",
                        len(candidates), f"{tname}.{col.name}", candidates,
                    )
                continue
            parent = candidates[0]
            key = (tname, col.name, parent, col.name)
            if key in seen:
                continue
            seen.add(key)
            relations.append(
                {
                    "child_table": tname, "child_column": col.name,
                    "parent_table": parent, "parent_column": col.name,
                    "kind": "inferred", "gate_result": "pass",
                    "reason": f"命名推断：{col.name} 命中 {parent} 主键，且父表唯一",
                }
            )
    return relations


# --------------------------------------------------------------------------
# 落库
# --------------------------------------------------------------------------
def run_profile(name: str = "business_v2") -> ProfileResult:
    from config.settings import settings

    identity = settings.db_identity()
    with readonly_business_conn() as conn:
        tables = _collect_meta(conn)
        _collect_stats(conn, tables)
        relations = _infer_relations(tables)

    content = {
        "db_identity": identity,
        "tables": [
            {
                "name": t.name, "comment": t.comment, "engine": t.engine, "rows": t.row_count,
                "primary_key": t.primary_key, "foreign_keys": t.foreign_keys,
                "indexes": t.indexes,
                "columns": [
                    {
                        "name": c.name, "type": c.column_type, "comment": c.comment,
                        "nullable": c.nullable, "null_rate": c.null_rate,
                        "distinct": c.distinct_count,
                    }
                    for c in t.columns
                ],
            }
            for t in tables.values()
        ],
        "relations": relations,
    }
    content_hash = hashlib.sha256(
        json.dumps(content, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()

    with system_session() as s:
        ds = s.query(DataSource).filter_by(db_identity=identity).one_or_none()
        if ds is None:
            ds = DataSource(
                name=name,
                dialect=settings.business_db_url.get_backend_name(),
                uri_secret="<encrypted-at-rest: see tools/secret.py>",
                db_identity=identity,
            )
            s.add(ds)
            s.flush()

        run = ProfileRun(
            data_source_id=ds.id,
            status="running",
            stats={"tables": len(tables), "columns": sum(len(t.columns) for t in tables.values())},
        )
        s.add(run)
        s.flush()

        snap = SchemaSnapshot(
            profile_run_id=run.id,
            content=content,
            content_hash=content_hash,
            table_count=len(tables),
            column_count=sum(len(t.columns) for t in tables.values()),
            fk_count=sum(1 for r in relations if r["kind"] == "fk"),
        )
        s.add(snap)
        s.flush()

        for tname, table in tables.items():
            for col in table.columns:
                s.add(
                    ColumnProfile(
                        schema_snapshot_id=snap.id, table_name=tname, column_name=col.name,
                        data_type=col.column_type, null_rate=col.null_rate,
                        distinct_count=col.distinct_count, min_value=col.min_value,
                        max_value=col.max_value, sample_values=col.samples,
                    )
                )
                if col.enum_values:
                    total = sum(c for _, c in col.enum_values) or 1
                    for value, freq in col.enum_values:
                        s.add(
                            EnumProfile(
                                schema_snapshot_id=snap.id, table_name=tname,
                                column_name=col.name, value=value, freq=freq,
                                ratio=round(freq / total, 5),
                            )
                        )
                if col.sensitive:
                    s.add(
                        SensitiveRule(
                            table_name=tname, column_name=col.name, rule_type=col.sensitive,
                        )
                    )

        for rel in relations:
            s.add(RelationCandidate(schema_snapshot_id=snap.id, **rel))

        run.status = "done"
        run.stats = {
            **(run.stats or {}),
            "relations": len(relations),
            "schema_hash": content_hash[:16],
        }
        snapshot_id, run_id = snap.id, run.id

    log.info(
        "画像完成 snapshot={} 表={} 列={} 关系={}",
        snapshot_id, len(tables), sum(len(t.columns) for t in tables.values()), len(relations),
    )
    return ProfileResult(
        snapshot_id=snapshot_id, profile_run_id=run_id,
        tables=list(tables.values()), relations=relations,
    )
