"""词典存储（画像之外的唯一写入侧）。

四条不可让步的规则：
1. **发布不可变**：`build_snapshot()` 只新增 release，从不修改旧内容；在线读只认 `is_current = 1` 那一条。
2. **指纹里不含口令/时间戳**：同一内容必须得到同一 hash，否则"内容相同"无从判断。
3. **别名、关系全部物化进 `content`**：运行时一次查询读到全部，不回查活表 ——
   这是"快照真不可变"的前提（旧版还会回查 `lex_alias`，改别名状态会即时影响已发布快照）。
4. **关系只有一份**：来自 `prof_relation`（画像域），词典表不存 relation 条目，
   构建时物化进 `content.relations`。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from db.models import (
    RETRIEVABLE,
    Alias,
    Entry,
    Evidence,
    ProfRelation,
    ProfSnapshot,
    Release,
)
from db.session import system_session
from lexicon.state import ensure_transition
from telemetry.logger import get_logger

log = get_logger(__name__)

SNAPSHOT_SCHEMA_VERSION = 1


@dataclass
class SnapshotBundle:
    """发布快照的内存表示，检索层只吃这个对象，不碰数据库。"""

    snapshot_id: int
    entity_count: int
    alias_count: int
    content_hash: str
    terms: list[dict[str, Any]] = field(default_factory=list)
    values: list[dict[str, Any]] = field(default_factory=list)
    metrics: list[dict[str, Any]] = field(default_factory=list)
    relations: list[dict[str, Any]] = field(default_factory=list)
    aliases: dict[int, list[str]] = field(default_factory=dict)


# --------------------------------------------------------------------------
# 写入
# --------------------------------------------------------------------------
def upsert_entity(
    session: Session,
    *,
    entity_type: str,
    name: str,
    table_name: str | None = None,
    column_name: str | None = None,
    business_name: str | None = None,
    biz_desc: str | None = None,
    usage_rule: str | None = None,
    meta: dict[str, Any] | None = None,
    source: str = "profile",
    scope: str = "shared",
    confidence: float | None = None,
    status: str = "candidate",
) -> tuple[Entry, bool]:
    """按 (type, name, scope) 唯一键写入。返回 (条目, 是否新建)。

    没有版本表了：内容变了直接改，`updated_at` 由 ORM 的 onupdate 维护。
    "改之前长什么样"不再是库的责任 —— 这是精简的代价，已在设计文档 §8 写明。
    """
    entry = session.execute(
        select(Entry).filter_by(entity_type=entity_type, name=name, scope=scope)
    ).scalar_one_or_none()

    if entry is None:
        now = datetime.now()
        entry = Entry(
            entity_type=entity_type, name=name, scope=scope, table_name=table_name,
            column_name=column_name, business_name=business_name, biz_desc=biz_desc,
            usage_rule=usage_rule, meta=meta, source=source, confidence=confidence,
            status=status,
            valid_from=now, verified_at=now,
        )
        session.add(entry)
        session.flush()
        return entry, True

    # 内容没变就不动它：无关重跑不该刷 updated_at
    changed = {
        "biz_desc": biz_desc, "usage_rule": usage_rule, "table_name": table_name,
        "column_name": column_name, "business_name": business_name, "meta": meta,
    }
    for key, value in changed.items():
        if value is not None and getattr(entry, key) != value:
            setattr(entry, key, value)
    return entry, False


def add_alias(
    session: Session, entity_id: int, alias: str, alias_type: str = "term",
    status: str = "candidate",
) -> None:
    """别名与条目同样有状态。**新建默认 candidate** —— 别名也是知识，也要过审核。"""
    exists = session.execute(
        select(Alias.id).filter_by(entry_id=entity_id, alias=alias, alias_type=alias_type)
    ).scalar_one_or_none()
    if exists is None:
        session.add(
            Alias(entry_id=entity_id, alias=alias, alias_type=alias_type, status=status)
        )


def add_evidence(
    session: Session, entity_id: int | None, *, kind: str, claim: str,
    support: dict[str, Any] | None, source: dict[str, Any] | None,
    confidence: float = 1.0, layer: str = "L3",
) -> None:
    """证据卡。`layer` 参数保留兼容，但不再落列（v2 用 `kind` 表达来源层级）。"""
    seq = (
        session.execute(
            select(Evidence.seq).filter_by(entry_id=entity_id).order_by(Evidence.seq.desc())
        ).scalars().first()
        or 0
    ) + 1
    session.add(
        Evidence(
            entry_id=entity_id, seq=seq, kind=kind, claim=claim, support=support,
            source=source, confidence=confidence,
        )
    )


def transition(
    session: Session, entry: Entry, dst: str, *, operator: str, reason: str
) -> None:
    """唯一允许改状态的地方：校验迁移 + 别名跟随。

    没有版本表与审计表，`operator/reason` 只进日志 —— 这是可追溯性的下限（设计文档 §8）。
    """
    src = entry.status
    ensure_transition(src, dst)
    entry.status = dst
    # 别名跟条目走：条目放行，它的别名一起放行；条目下架，别名一起下架。
    # 不这样做的话，'active 条目 + candidate 别名' 会在下一次 build_snapshot 里混进线上。
    alias_status = "active" if dst in RETRIEVABLE else "deprecated"
    for alias in session.execute(select(Alias).filter_by(entry_id=entry.id)).scalars():
        alias.status = alias_status
    log.info("状态迁移 {} → {}（{}）：{}", src, dst, operator, reason)


def promote_all(*, operator: str = "dev-bootstrap", reason: str = "") -> int:
    """开发期直通：candidate → active（走状态机，不直写库）。

    ⚠️ 这是**工具函数**而非开关，出现在调用栈里藏不住。
    """
    promoted = 0
    with system_session() as s:
        pending = list(s.execute(select(Entry).where(Entry.status == "candidate")).scalars())
        for entry in pending:
            transition(s, entry, "active", operator=operator, reason=reason or "开发期放行")
            promoted += 1
    log.info("开发期放行 {} 条：candidate → active", promoted)
    return promoted


# --------------------------------------------------------------------------
# 发布（原 build_snapshot）
# --------------------------------------------------------------------------
def build_snapshot(created_by: str = "bootstrap", note: str | None = None) -> SnapshotBundle:
    """把当前可检索条目 + 关系物化成一份发布快照，并原子切换 `is_current`。"""
    with system_session() as s:
        entries = (
            s.execute(select(Entry).where(Entry.status.in_(tuple(RETRIEVABLE))))
            .scalars().all()
        )
        aliases_by_entry: dict[int, list[str]] = {}
        for alias in s.execute(
            select(Alias).where(Alias.status.in_(tuple(RETRIEVABLE)))
        ).scalars():
            aliases_by_entry.setdefault(alias.entry_id, []).append(alias.alias)

        profile_snapshot_id = s.execute(
            select(ProfSnapshot.id).order_by(ProfSnapshot.id.desc()).limit(1)
        ).scalar()
        relations: list[ProfRelation] = []
        if profile_snapshot_id is not None:
            relations = list(
                s.execute(
                    select(ProfRelation).where(
                        ProfRelation.snapshot_id == profile_snapshot_id,
                        ProfRelation.gate_result == "pass",
                    )
                ).scalars()
            )

        content = _serialize(entries, aliases_by_entry, relations)
        content_hash = hashlib.sha256(
            json.dumps(content, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()

        rel = s.execute(select(Release).filter_by(content_hash=content_hash)).scalar_one_or_none()
        # 条目数 = 列/值/指标 + 关系。关系在库里另有 `prof_relation` 作为事实来源，
        # 但它在发布内容里同样占一条，所以计数必须把它算上 ——
        # 否则 `/api/lexicon/status` 报 293、日志与 `/healthz` 报 311，同一件事两个数。
        expected_entries = len(entries) + len(relations)
        expected_aliases = sum(len(v) for v in aliases_by_entry.values())
        if rel is None:
            rel = Release(
                content=content,
                content_hash=content_hash,
                entry_count=expected_entries,
                alias_count=expected_aliases,
                from_profile_snapshot_id=profile_snapshot_id,
                built_by=created_by,
                note=note,
            )
            s.add(rel)
            s.flush()
        else:
            log.info("内容未变化，复用发布 {}（不新增版本）", rel.id)
            # 冗余计数随时可由 content 重建：内容没变但计数不对（历史 bug 留下的行）就顺手修正。
            # 冗余字段不带校验，迟早会和事实分叉 —— 这里就是那次分叉。
            if rel.entry_count != expected_entries:
                log.warning(
                    "发布 {} 条目计数不一致：库里 {} / 实际 {}，已修正",
                    rel.id, rel.entry_count, expected_entries,
                )
                rel.entry_count = expected_entries
            if rel.alias_count != expected_aliases:
                rel.alias_count = expected_aliases

        # 先清后置：`current_uk` 上的唯一索引只允许一行为 1
        s.execute(update(Release).where(Release.is_current.is_(True)).values(is_current=False))
        rel.is_current = True
        s.flush()

        bundle = _to_bundle(rel)

    log.info(
        "发布就绪 id={} 条目={} 别名={} 关系={} hash={}",
        bundle.snapshot_id, bundle.entity_count, bundle.alias_count,
        len(bundle.relations), bundle.content_hash[:12],
    )
    return bundle


def _serialize(
    entries: list[Entry],
    aliases: dict[int, list[str]],
    relations: list[ProfRelation],
) -> dict[str, Any]:
    buckets: dict[str, list[dict[str, Any]]] = {
        "terms": [], "values": [], "metrics": [], "relations": [],
    }
    key = {"term": "terms", "value": "values", "metric": "metrics"}
    for e in entries:
        buckets[key[e.entity_type]].append(
            {
                "id": e.id,
                "name": e.name,
                "business_name": e.business_name,
                "biz_desc": e.biz_desc,
                "usage_rule": e.usage_rule,
                "table": e.table_name,
                "column": e.column_name,
                "meta": e.meta or {},
                "aliases": sorted(aliases.get(e.id, [])),
                "status": e.status,
            }
        )
    for r in relations:
        buckets["relations"].append(
            {
                "id": r.id,
                "name": f"{r.child_table}.{r.child_column}->{r.parent_table}.{r.parent_column}",
                "table": r.child_table,
                "column": r.child_column,
                "biz_desc": r.reason or "",
                "meta": {
                    "child": [r.child_table, r.child_column],
                    "parent": [r.parent_table, r.parent_column],
                    "kind": r.kind,
                },
                "aliases": [],
                "status": "active",
            }
        )
    return {"schema_version": SNAPSHOT_SCHEMA_VERSION, **buckets}


def _to_bundle(rel: Release) -> SnapshotBundle:
    c = rel.content or {}
    terms = list(c.get("terms") or [])
    values = list(c.get("values") or [])
    metrics = list(c.get("metrics") or [])
    relations = list(c.get("relations") or [])
    aliases = {
        int(item["id"]): list(item.get("aliases") or [])
        for item in terms + values + metrics
        if item.get("id") is not None
    }
    return SnapshotBundle(
        snapshot_id=rel.id,
        entity_count=len(terms) + len(values) + len(metrics) + len(relations),
        alias_count=rel.alias_count,
        content_hash=rel.content_hash,
        terms=terms,
        values=values,
        metrics=metrics,
        relations=relations,
        aliases=aliases,
    )


# --------------------------------------------------------------------------
# 读取（运行时唯一入口）
# --------------------------------------------------------------------------
def current_snapshot_id() -> int | None:
    with system_session() as s:
        return s.execute(
            select(Release.id).where(Release.is_current.is_(True))
        ).scalar_one_or_none()


def load_snapshot(snapshot_id: int | None = None) -> SnapshotBundle | None:
    """读发布快照；不传则读 `is_current = 1`。

    不传 id 时**不读 `lex_entry` 活表**（那是写入侧）—— 一次查询拿到全部内容。
    """
    with system_session() as s:
        if snapshot_id is None:
            rel = s.execute(
                select(Release).where(Release.is_current.is_(True))
            ).scalar_one_or_none()
        else:
            rel = s.get(Release, snapshot_id)
        return _to_bundle(rel) if rel is not None else None


def profile_alignment_warning() -> str | None:
    """发布快照与当前结构快照是否同一批画像。不一致返回告警文本（不抛异常）。

    错配不是"错"，是"该重建发布了"；但必须报警 —— 旧口径配新结构**不会报错**，只会悄悄答错。
    """
    with system_session() as s:
        rel = s.execute(
            select(Release).where(Release.is_current.is_(True))
        ).scalar_one_or_none()
        latest = s.execute(
            select(ProfSnapshot.id).order_by(ProfSnapshot.id.desc()).limit(1)
        ).scalar()
    if rel is None or latest is None or rel.from_profile_snapshot_id is None:
        return None
    if int(rel.from_profile_snapshot_id) != int(latest):
        return (
            f"知识发布基于画像快照 {rel.from_profile_snapshot_id}，当前结构快照是 {latest}："
            "两者不同步，建议重建发布（旧口径配新结构不报错，只会悄悄答错）"
        )
    return None
