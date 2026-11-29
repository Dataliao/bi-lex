"""词典域 5 张表：只装"人审过的知识" + 承载审核过程的那一张。

与最初的 `db/models/lexicon.py`（8 张）的差异：
- 删 `lex_version` / `lex_audit`：它们的服务对象是"逐条回滚"与"谁改的"。
- 保留一张 `lex_changeset`：挖掘产出必须有落点，否则"待审候选"只能活在接口的返回值里。
- `lex_snapshot` + `lex_pointer` 合并为一张 `lex_release`：单行 current 靠唯一索引守住，
  比 `CHECK(id = 1) + 手工写 id=1` 干净，也少一张表。
- `relation` 不再是条目类型：关系归画像域（`prof_relation`）。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    Computed,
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

# 四态（旧库六态砍掉 validating 与 rolled_back，理由见设计文档 §5 决策 3）
ENTITY_TYPES = ("term", "value", "metric")
ENTITY_STATUSES = ("candidate", "active", "stale", "deprecated")

# 会进快照、被检索到的状态。stale 仍在里面：作废需要人明确判断。
RETRIEVABLE = frozenset({"active", "stale"})


class Entry(Base, TimestampMixin):
    """词典条目：term（字段术语）/ value（值级别名）/ metric（指标口径）。"""

    __tablename__ = "lex_entry"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    entity_type: Mapped[str] = mapped_column(String(16), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    scope: Mapped[str] = mapped_column(String(64), nullable=False, server_default=text("'shared'"))
    business_name: Mapped[str | None] = mapped_column(String(128))
    biz_desc: Mapped[str | None] = mapped_column(Text)       # 事实型：这列是什么
    usage_rule: Mapped[str | None] = mapped_column(Text)      # 规则型：何时该过滤/聚合
    table_name: Mapped[str | None] = mapped_column(String(64))
    column_name: Mapped[str | None] = mapped_column(String(64))
    meta: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default=text("'candidate'"))
    confidence: Mapped[float | None] = mapped_column(Numeric(5, 4))
    source: Mapped[str | None] = mapped_column(String(32))   # profile | manual | seed
    domain_tag: Mapped[str | None] = mapped_column(String(64))
    valid_from: Mapped[datetime | None] = mapped_column(DateTime)
    valid_to: Mapped[datetime | None] = mapped_column(DateTime)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime)

    __table_args__ = (
        UniqueConstraint("entity_type", "name", "scope", name="uq_lex_entry_identity"),
        CheckConstraint(
            "entity_type in ('term','value','metric')", name="entry_type"
        ),
        CheckConstraint(
            "status in ('candidate','active','stale','deprecated')", name="entry_status"
        ),
        {"comment": "词典条目；relation 不在此表"},
    )


class Alias(Base):
    """术语别名与值级别名同表。值别名的物理值放 `lex_entry.meta['value']`。

    表名带 `lex_entry_` 前缀而不是沿用 `lex_alias`：旧库那张 `lex_alias` 还在用，
    同库同名无法共存。既然最终只留这一张，就把归属写进名字，避免"先建再改名"的来回折腾。
    """

    __tablename__ = "lex_entry_alias"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    entry_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("lex_entry.id", ondelete="CASCADE"), nullable=False
    )
    alias: Mapped[str] = mapped_column(String(128), nullable=False)
    alias_type: Mapped[str] = mapped_column(String(8), nullable=False, server_default=text("'term'"))
    weight: Mapped[float] = mapped_column(Numeric(4, 3), nullable=False, server_default=text("1.000"))
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default=text("'candidate'"))
    source: Mapped[str | None] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=text("CURRENT_TIMESTAMP")
    )

    __table_args__ = (
        UniqueConstraint("entry_id", "alias", "alias_type", name="uq_lex_alias_triple"),
        CheckConstraint("alias_type in ('term','value')", name="alias_type"),
        {"comment": "术语别名与值级别名同表"},
    )


class Evidence(Base):
    """证据卡。`claim` 里的每个数字必须能在 `support` 找到（代码装配，模型不自证）。

    `source` 里写的 snapshot_id 是**值**，故意不设外键 —— 设了就把两个域绑死：
    画像重采要么被阻塞、要么级联删掉知识。代价是画像快照被删后证据会悬空，
    靠"画像快照永不删"这条应用约定兜住。
    """

    __tablename__ = "lex_entry_evidence"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    entry_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("lex_entry.id", ondelete="CASCADE")
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    claim: Mapped[str] = mapped_column(Text, nullable=False)
    support: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    source: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    confidence: Mapped[float | None] = mapped_column(Numeric(5, 4))
    pii_level: Mapped[str] = mapped_column(String(8), nullable=False, server_default=text("'none'"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=text("CURRENT_TIMESTAMP")
    )

    __table_args__ = (
        UniqueConstraint("entry_id", "seq", name="uq_lex_evidence_seq"),
        {"comment": "证据卡；指向画像快照，画像侧不反向引用"},
    )


class Changeset(Base, TimestampMixin):
    """一次挖掘产出的待审批次（`origin='mined'`），也是审核与上线的单位。

    **payload 自包含**：`{"changes": [...], "source": {question, sql, model, ...}}`。
    改动清单不落成 `lex_entry(status='candidate')` 行 —— 预写会带来"驳回后残留 candidate"
    的清理负担，而且会让"正在审核"和"已经生效"在库里长成一个样子。审核看的永远是 payload，
    只有 `approve` 那一刻才写 `lex_entry` / `lex_entry_alias`。

    `release_id` 用**值引用**而不是外键：变更集属于审计痕迹，发布属于运行时状态，
    绑死了就没法单独清理发布历史（跨域不设 FK，同 `lex_entry_evidence.source`）。
    """

    __tablename__ = "lex_changeset"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    origin: Mapped[str] = mapped_column(String(16), nullable=False, server_default=text("'mined'"))
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default=text("'draft'"))
    payload: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    reviewed_by: Mapped[str | None] = mapped_column(String(64))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime)
    signed_by: Mapped[str | None] = mapped_column(String(64))
    signed_at: Mapped[datetime | None] = mapped_column(DateTime)
    release_id: Mapped[int | None] = mapped_column(BigInteger)
    note: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint("origin in ('mined','manual')", name="changeset_origin"),
        CheckConstraint("status in ('draft','signed','discarded')", name="changeset_status"),
        Index("ix_lex_changeset_status", "status", "origin"),
    )


class Release(Base):
    """发布快照 + 当前指针（合并旧 lex_snapshot + lex_pointer）。

    运行时只读这张表的一行：`SELECT content FROM lex_release WHERE is_current = 1`。
    别名、关系全部物化在 content 里 —— 不再回查活表，快照才是真不可变。

    `current_uk` 是生成列：MySQL 唯一索引允许多个 NULL，所以
    `IF(is_current = 1, 1, NULL)` 天然表达"最多一行为真"，且历史版本可共存。
    """

    __tablename__ = "lex_release"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    content: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    entry_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    alias_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    # 知识基于哪次画像构建 —— 用于"词典版本与结构版本错配"告警
    from_profile_snapshot_id: Mapped[int | None] = mapped_column(BigInteger)
    is_current: Mapped[bool] = mapped_column(nullable=False, server_default=text("0"))
    current_uk: Mapped[int | None] = mapped_column(
        SmallInteger,
        Computed("IF(is_current = 1, 1, NULL)", persisted=True),
        nullable=True,
    )
    built_by: Mapped[str | None] = mapped_column(String(64))
    note: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=text("CURRENT_TIMESTAMP")
    )

    __table_args__ = (
        UniqueConstraint("content_hash", name="uq_lex_release_hash"),
        UniqueConstraint("current_uk", name="uq_lex_release_current"),
        {"comment": "发布快照 + 当前指针"},
    )
