"""词典侧 8 张表（M3）。

设计要点（计划 §2.6）：
- D1 `lex_snapshot` 不可变 + `lex_pointer` 单行原子切换，检索层只认 snapshot_id。
- D2 四类条目共用 `lex_entity`，类型特有字段进 `meta`；术语别名与值级别名同表。
- D3 `biz_desc`（事实型）与 `usage_rule`（规则型）物理分离 —— 混用会重演注释净 −5。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from db.base import Base, TimestampMixin

ENTITY_TYPES = ("term", "value", "metric", "relation")

# 六态状态机；迁移关系不在库里约束，由 lexicon/models.py 的显式字典校验
ENTITY_STATUSES = ("candidate", "validating", "active", "stale", "deprecated", "rolled_back")


class LexEntity(Base, TimestampMixin):
    __tablename__ = "lex_entity"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    entity_type: Mapped[str] = mapped_column(String(16), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    business_name: Mapped[str | None] = mapped_column(String(128))
    biz_desc: Mapped[str | None] = mapped_column(Text)       # 事实型：这列是什么
    usage_rule: Mapped[str | None] = mapped_column(Text)     # 规则型：何时该过滤/聚合
    table_name: Mapped[str | None] = mapped_column(String(64))
    column_name: Mapped[str | None] = mapped_column(String(64))
    meta: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default=text("'candidate'"))
    version_no: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    confidence: Mapped[float | None] = mapped_column(Numeric(5, 4))
    source: Mapped[str | None] = mapped_column(String(32))
    valid_from: Mapped[datetime | None] = mapped_column(DateTime)
    valid_to: Mapped[datetime | None] = mapped_column(DateTime)
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime)
    scope: Mapped[str] = mapped_column(String(64), nullable=False, server_default=text("'shared'"))
    domain_tag: Mapped[str | None] = mapped_column(String(64))
    origin_entity_id: Mapped[int | None] = mapped_column(BigInteger)

    __table_args__ = (
        CheckConstraint(
            "entity_type in ('term','value','metric','relation')", name="entity_type"
        ),
        CheckConstraint(
            "status in ('candidate','validating','active','stale','deprecated','rolled_back')",
            name="status",
        ),
        UniqueConstraint("entity_type", "name", "scope", name="uq_lex_entity_type_name_scope"),
        Index("ix_lex_entity_table_column", "table_name", "column_name"),
        Index("ix_lex_entity_status", "status"),
    )


class LexAlias(Base, TimestampMixin):
    """术语别名与值级别名同表。值别名的物理值放 `lex_entity.meta['value']`。"""

    __tablename__ = "lex_alias"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    entity_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("lex_entity.id", ondelete="CASCADE"), nullable=False
    )
    alias: Mapped[str] = mapped_column(String(128), nullable=False)
    alias_type: Mapped[str] = mapped_column(String(8), nullable=False, server_default=text("'term'"))
    weight: Mapped[float] = mapped_column(Numeric(4, 3), nullable=False, server_default=text("1.000"))
    source: Mapped[str | None] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default=text("'candidate'"))

    __table_args__ = (
        CheckConstraint("alias_type in ('term','value')", name="alias_type"),
        UniqueConstraint("entity_id", "alias", "alias_type", name="uq_lex_alias_entity_alias_type"),
    )


class LexEvidence(Base, TimestampMixin):
    """证据卡。`claim` 里的每个数字必须能在 `support` 中找到（D4：代码装配，模型不自证）。"""

    __tablename__ = "lex_evidence"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    entity_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("lex_entity.id", ondelete="CASCADE")
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    claim: Mapped[str] = mapped_column(Text, nullable=False)
    support: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    source: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    confidence: Mapped[float | None] = mapped_column(Numeric(5, 4))
    layer: Mapped[str | None] = mapped_column(String(8))
    pii_level: Mapped[str] = mapped_column(String(8), nullable=False, server_default=text("'none'"))

    __table_args__ = (
        UniqueConstraint("entity_id", "seq", name="uq_lex_evidence_entity_seq"),
        Index("ix_lex_evidence_kind", "kind"),
    )


class LexVersion(Base):
    """条目级版本历史，只追加。回滚 = 以旧内容生成新版本（copy-on-write）。"""

    __tablename__ = "lex_version"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    entity_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("lex_entity.id", ondelete="CASCADE"), nullable=False
    )
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot_id: Mapped[int | None] = mapped_column(BigInteger)
    before: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    after: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    action: Mapped[str] = mapped_column(String(16), nullable=False)
    operator: Mapped[str | None] = mapped_column(String(64))
    reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=text("CURRENT_TIMESTAMP"))

    __table_args__ = (
        UniqueConstraint("entity_id", "version_no", name="uq_lex_version_entity_version"),
    )


class LexChangeset(Base, TimestampMixin):
    """变更集：审核成本从 O(条目) 降到 O(变更集)。"""

    __tablename__ = "lex_changeset"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default=text("'draft'"))
    base_snapshot_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("lex_snapshot.id", ondelete="RESTRICT")
    )
    candidate_snapshot_id: Mapped[int | None] = mapped_column(BigInteger)
    replay_run_id: Mapped[int | None] = mapped_column(BigInteger)
    verdict: Mapped[str | None] = mapped_column(String(16))
    # 变更集必须**自包含**：payload 里放 [{op, entity_type, name, alias, reason, score}]。
    # 21 张表不变，只加一列 —— 没有它，变更集就只能靠"事后猜哪些候选属于它"，复核无从谈起（D5）。
    payload: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    signed_by: Mapped[str | None] = mapped_column(String(64))
    signed_at: Mapped[datetime | None] = mapped_column(DateTime)

    __table_args__ = (
        CheckConstraint(
            "status in ('draft','replaying','rejected','needs_review','signed','applied','rolled_back')",
            name="status",
        ),
    )


class LexSnapshot(Base):
    """不可变快照。物化 JSON + 内容哈希。"""

    __tablename__ = "lex_snapshot"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    content: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    alias_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    created_by: Mapped[str | None] = mapped_column(String(64))
    note: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=text("CURRENT_TIMESTAMP"))

    __table_args__ = (
        UniqueConstraint("content_hash", name="uq_lex_snapshot_content_hash"),
    )


class LexPointer(Base):
    """单行指针。id 恒为 1；切换在一个事务里 UPDATE 完事，天然无半更新窗口。"""

    __tablename__ = "lex_pointer"

    # 不能自增：MySQL 3818 禁止 CHECK 约束引用 AUTO_INCREMENT 列，
    # 而单行指针的语义正是靠 CHECK(id = 1) 守住。写入时显式给 id=1。
    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=False)
    current_snapshot_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("lex_snapshot.id", ondelete="RESTRICT")
    )
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=text("CURRENT_TIMESTAMP"))

    __table_args__ = (CheckConstraint("id = 1", name="single_row"),)


class LexAudit(Base):
    """只读追加审计。应用层不提供 UPDATE/DELETE 接口（S9 验收③）。"""

    __tablename__ = "lex_audit"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    actor: Mapped[str | None] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    target: Mapped[str | None] = mapped_column(String(128))
    payload: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=text("CURRENT_TIMESTAMP"))

    __table_args__ = (Index("ix_lex_audit_target_created", "target", "created_at"),)
