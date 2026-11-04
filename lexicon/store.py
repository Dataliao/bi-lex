"""词典存储（M3 的 L2 层）。

两条不可让步的规则：
1. **快照不可变**：`build_snapshot()` 只新增，不修改旧快照；在线读写只认 `lex_pointer` 指向的那个 id。
2. **指纹里不含口令/时间戳**：同一内容必须得到同一 hash，否则"内容相同"这件事无从判断。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from db.models import (
    LexAlias,
    LexAudit,
    LexEntity,
    LexEvidence,
    LexPointer,
    LexSnapshot,
    LexVersion,
)
from db.session import system_session
from lexicon.freshness import normalize_ts
from lexicon.state import RETRIEVABLE, ensure_transition
from telemetry.logger import get_logger

log = get_logger(__name__)

SNAPSHOT_SCHEMA_VERSION = 1


@dataclass
class SnapshotBundle:
    """快照的内存表示，检索层只吃这个对象，不碰数据库。"""

    snapshot_id: int
    entity_count: int
    alias_count: int
    content_hash: str
    terms: list[dict[str, Any]] = field(default_factory=list)
    values: list[dict[str, Any]] = field(default_factory=list)
    metrics: list[dict[str, Any]] = field(default_factory=list)
    relations: list[dict[str, Any]] = field(default_factory=list)
    aliases: dict[str, list[str]] = field(default_factory=dict)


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
) -> tuple[LexEntity, bool]:
    """按 (type, name, scope) 唯一键写入。返回 (实体, 是否新建)。"""
    entity = session.execute(
        select(LexEntity).filter_by(entity_type=entity_type, name=name, scope=scope)
    ).scalar_one_or_none()

    if entity is None:
        now = datetime.now()
        entity = LexEntity(
            entity_type=entity_type, name=name, scope=scope, table_name=table_name,
            column_name=column_name, business_name=business_name, biz_desc=biz_desc,
            usage_rule=usage_rule, meta=meta, source=source, confidence=confidence,
            status=status, version_no=1,
            # 冷启动的知识来自本次画像扫描，等于刚核过 —— 起算点设成现在，
            # 否则永远算不出"多久没核"，时效机制就形同虚设。
            valid_from=now, last_verified_at=now,
        )
        session.add(entity)
        session.flush()
        session.add(
            LexVersion(
                entity_id=entity.id, version_no=1, action="create",
                after=_entity_payload(entity), operator=source, reason="首次写入",
            )
        )
        return entity, True

    # 内容没变就不造版本，否则版本历史会被无关重跑灌满
    changed = {
        "biz_desc": biz_desc, "usage_rule": usage_rule, "table_name": table_name,
        "column_name": column_name, "business_name": business_name, "meta": meta,
    }
    dirty = {k: v for k, v in changed.items() if v is not None and getattr(entity, k) != v}
    if dirty:
        before = _entity_payload(entity)
        for key, value in dirty.items():
            setattr(entity, key, value)
        entity.version_no += 1
        session.add(
            LexVersion(
                entity_id=entity.id, version_no=entity.version_no, action="update",
                before=before, after=_entity_payload(entity), operator=source,
                reason="内容变更：" + ",".join(sorted(dirty)),
            )
        )
    return entity, False


def _entity_payload(e: LexEntity) -> dict[str, Any]:
    return {
        "name": e.name, "business_name": e.business_name, "biz_desc": e.biz_desc,
        "usage_rule": e.usage_rule, "table_name": e.table_name, "column_name": e.column_name,
        "status": e.status, "meta": e.meta,
    }


def add_alias(
    session: Session, entity_id: int, alias: str, alias_type: str = "term",
    status: str = "candidate",
) -> None:
    """别名与实体同样有状态。**新建默认 candidate** —— 别名也是知识，也要过审核。

    例外只在冷启动：`bootstrap` 建的实体走 `promote_all()`，别名随之放行（见 `transition`）。
    """
    exists = session.execute(
        select(LexAlias.id).filter_by(entity_id=entity_id, alias=alias, alias_type=alias_type)
    ).scalar_one_or_none()
    if exists is None:
        session.add(
            LexAlias(entity_id=entity_id, alias=alias, alias_type=alias_type, status=status)
        )


def add_evidence(
    session: Session, entity_id: int | None, *, kind: str, claim: str,
    support: dict[str, Any] | None, source: dict[str, Any] | None,
    confidence: float = 1.0, layer: str = "L3",
) -> None:
    seq = (
        session.execute(
            select(LexEvidence.seq).filter_by(entity_id=entity_id).order_by(LexEvidence.seq.desc())
        ).scalars().first()
        or 0
    ) + 1
    session.add(
        LexEvidence(
            entity_id=entity_id, seq=seq, kind=kind, claim=claim, support=support,
            source=source, confidence=confidence, layer=layer,
        )
    )


def transition(
    session: Session, entity: LexEntity, dst: str, *, operator: str, reason: str
) -> None:
    """唯一允许改状态的地方：校验迁移 + 记版本 + 记审计。"""
    src = entity.status
    ensure_transition(src, dst)
    before = _entity_payload(entity)
    before_alias = [
        a.alias for a in session.execute(
            select(LexAlias).filter_by(entity_id=entity.id)
        ).scalars()
    ]
    entity.status = dst
    entity.version_no += 1
    # 别名跟实体走：实体放行，它的别名一起放行；实体下架，别名一起下架。
    # 不这样做的话，'active 实体 + candidate 别名' 会在下一次 build_snapshot 里混进线上（S8 验收④）。
    alias_status = "active" if dst in RETRIEVABLE else "deprecated"
    for alias in session.execute(select(LexAlias).filter_by(entity_id=entity.id)).scalars():
        alias.status = alias_status
    session.add(
        LexVersion(
            entity_id=entity.id, version_no=entity.version_no, action="transition",
            before=before, after=_entity_payload(entity), operator=operator,
            reason=f"{src} → {dst}：{reason}",
        )
    )
    session.add(
        LexAudit(
            actor=operator, action="transition", target=f"entity:{entity.id}",
            payload={
                "from": src, "to": dst, "reason": reason,
                "aliases": before_alias, "alias_status": alias_status,
            },
        )
    )


def promote_all(*, operator: str = "dev-bootstrap", reason: str = "") -> int:
    """开发期直通：candidate → validating → active。

    ⚠️ 生产不允许这样批量放行，必须走 changeset + 回放 + 签署（S8）。
    这里显式留成一个**工具函数**而不是一个开关，就是为了让它出现在调用栈里、藏不住。
    两步都走状态机，不直接写库 —— 否则状态机就成了摆设。
    """
    promoted = 0
    with system_session() as s:
        pending = list(s.execute(select(LexEntity).where(LexEntity.status == "candidate")).scalars())
        for entity in pending:
            transition(s, entity, "validating", operator=operator, reason=reason or "开发期放行")
            transition(s, entity, "active", operator=operator, reason=reason or "开发期放行")
            promoted += 1
    log.info("开发期放行 {} 条：candidate → active（两步均走状态机）", promoted)
    return promoted


# --------------------------------------------------------------------------
# 快照
# --------------------------------------------------------------------------
def build_snapshot(created_by: str = "bootstrap", note: str | None = None) -> SnapshotBundle:
    """把当前 active 条目物化成一个不可变快照，并原子切换指针。"""
    with system_session() as s:
        entities = (
            s.execute(select(LexEntity).where(LexEntity.status.in_(tuple(RETRIEVABLE))))
            .scalars().all()
        )
        aliases_by_entity: dict[int, list[str]] = {}
        for alias in s.execute(
            select(LexAlias).where(LexAlias.status.in_(tuple(RETRIEVABLE)))
        ).scalars():
            aliases_by_entity.setdefault(alias.entity_id, []).append(alias.alias)

        content = _serialize(entities, aliases_by_entity)
        content_hash = hashlib.sha256(
            json.dumps(content, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()

        existing = s.execute(
            select(LexSnapshot).filter_by(content_hash=content_hash)
        ).scalar_one_or_none()
        if existing is not None:
            snap = existing
            log.info("内容未变化，复用快照 {}（不新增版本）", snap.id)
        else:
            snap = LexSnapshot(
                content=content, content_hash=content_hash,
                entity_count=len(entities),
                alias_count=sum(len(v) for v in aliases_by_entity.values()),
                created_by=created_by, note=note,
            )
            s.add(snap)
            s.flush()

        ptr = s.get(LexPointer, 1)
        if ptr is None:
            ptr = LexPointer(id=1, current_snapshot_id=snap.id)
            s.add(ptr)
        else:
            ptr.current_snapshot_id = snap.id
            ptr.updated_at = datetime.now()

        s.add(
            LexAudit(
                actor=created_by, action="snapshot_build", target=f"snapshot:{snap.id}",
                payload={"hash": content_hash[:16], "entities": len(entities)},
            )
        )
        bundle = _to_bundle(snap, aliases_by_entity)

    log.info(
        "快照就绪 id={} entities={} hash={}",
        bundle.snapshot_id, bundle.entity_count, bundle.content_hash[:12],
    )
    return bundle


def _serialize(entities: list[LexEntity], aliases: dict[int, list[str]]) -> dict[str, Any]:
    buckets: dict[str, list[dict[str, Any]]] = {
        "terms": [], "values": [], "metrics": [], "relations": [],
    }
    for e in entities:
        item = {
            "id": e.id,
            "name": e.name,
            "business_name": e.business_name,
            "biz_desc": e.biz_desc,
            "usage_rule": e.usage_rule,
            "table": e.table_name,
            "column": e.column_name,
            "meta": e.meta or {},
            "aliases": sorted(aliases.get(e.id, [])),
            # 时效信息随知识一起进快照：召回是热路径，不该每问一次去查两张表
            "status": e.status,
            "verified_at": normalize_ts(e.last_verified_at or e.valid_from),
            "valid_to": normalize_ts(e.valid_to),
        }
        key = {"term": "terms", "value": "values", "metric": "metrics", "relation": "relations"}[e.entity_type]
        buckets[key].append(item)
    return {"schema_version": SNAPSHOT_SCHEMA_VERSION, **buckets}


def _to_bundle(snap: LexSnapshot, aliases: dict[int, list[str]]) -> SnapshotBundle:
    c = snap.content
    return SnapshotBundle(
        snapshot_id=snap.id,
        entity_count=snap.entity_count,
        alias_count=snap.alias_count,
        content_hash=snap.content_hash,
        terms=c.get("terms", []),
        values=c.get("values", []),
        metrics=c.get("metrics", []),
        relations=c.get("relations", []),
        aliases={k: v for k, v in aliases.items()},
    )


# --------------------------------------------------------------------------
# 读取
# --------------------------------------------------------------------------
def current_snapshot_id() -> int | None:
    with system_session() as s:
        ptr = s.get(LexPointer, 1)
        return ptr.current_snapshot_id if ptr else None


def load_snapshot(snapshot_id: int | None = None) -> SnapshotBundle | None:
    """按 id 读快照；不传则读指针指向的那个。**不读 `lex_entity` 实时表**（那是写入侧）。"""
    with system_session() as s:
        if snapshot_id is None:
            ptr = s.get(LexPointer, 1)
            if ptr is None or ptr.current_snapshot_id is None:
                return None
            snapshot_id = ptr.current_snapshot_id
        snap = s.get(LexSnapshot, snapshot_id)
        if snap is None:
            return None
        entity_ids = [
            item["id"]
            for bucket in ("terms", "values", "metrics", "relations")
            for item in snap.content.get(bucket, [])
        ]
        aliases: dict[int, list[str]] = {}
        if entity_ids:
            for alias in s.execute(
                select(LexAlias).where(LexAlias.entity_id.in_(entity_ids))
            ).scalars():
                aliases.setdefault(alias.entity_id, []).append(alias.alias)
        return _to_bundle(snap, aliases)
