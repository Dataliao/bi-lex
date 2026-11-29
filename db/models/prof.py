"""画像域 5 张表（v2）：只装"从业务库算出来的事实"。

与旧 `db/models/profile.py` 的差异（见 docs/数据库精简设计.md）：
- `profile_run` 并入 `prof_snapshot`：一次采集 = 一张结构快照。
- `sensitive_rule` 并入 `prof_column`：脱敏是列属性，不是独立规则集。
- **没有任何外键指向词典域** —— 解耦在这一层落地（旧库有
  `column_profile.evidence_id → lex_evidence.id`，属于反向依赖）。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from db.base import Base, TimestampMixin


class ProfSource(Base, TimestampMixin):
    """数据源。单库场景只有一行，但保留 —— 换库是配置动作，不是改代码。"""

    __tablename__ = "prof_source"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    dialect: Mapped[str] = mapped_column(String(16), nullable=False, server_default=text("'mysql'"))
    # 加密后的 URI，禁止明文。comment 与 0001 迁移写进库的注释保持一致 ——
    # 模型不声明时 alembic 每次 autogenerate 都会多出一串 drop_table_comment。
    uri_secret: Mapped[str] = mapped_column(Text, nullable=False, comment="加密后的 URI，禁止明文")
    db_identity: Mapped[str] = mapped_column(String(200), nullable=False)
    is_readonly: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("1"))
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default=text("'active'"))

    __table_args__ = (
        UniqueConstraint("db_identity", name="uq_prof_source_identity"),
        {"comment": "数据源；单库场景一行"},
    )


class ProfSnapshot(Base):
    """结构快照 + 采集批次（合并旧 profile_run + schema_snapshot）。

    两张旧表永远 1:1，拆开只多一次 JOIN；批次状态就是快照的状态列。
    """

    __tablename__ = "prof_snapshot"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    source_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("prof_source.id", ondelete="CASCADE"), nullable=False
    )
    content: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    table_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    column_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    fk_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    # running | ok | failed —— 采集失败也要留一行，否则"为什么没有新快照"查不出来
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default=text("'ok'"))
    stats: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    error: Mapped[str | None] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(String(255))
    started_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=text("CURRENT_TIMESTAMP")
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)

    __table_args__ = (
        UniqueConstraint("source_id", "content_hash", name="uq_prof_snapshot_hash"),
        Index("ix_prof_snapshot_started", "started_at"),
        {"comment": "结构快照 + 采集批次"},
    )


class ProfColumn(Base):
    """列级事实 + 脱敏规则（合并旧 column_profile + sensitive_rule）。"""

    __tablename__ = "prof_column"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    snapshot_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("prof_snapshot.id", ondelete="CASCADE"), nullable=False
    )
    table_name: Mapped[str] = mapped_column(String(64), nullable=False)
    column_name: Mapped[str] = mapped_column(String(64), nullable=False)
    data_type: Mapped[str] = mapped_column(String(64), nullable=False)
    null_rate: Mapped[float | None] = mapped_column(Numeric(6, 5))
    distinct_count: Mapped[int | None] = mapped_column(BigInteger)
    # 极值用 VARCHAR：同一列可能是日期/金额/手机号，类型不定，转换交给上层
    min_value: Mapped[str | None] = mapped_column(String(255))
    max_value: Mapped[str | None] = mapped_column(String(255))
    samples: Mapped[list[Any] | None] = mapped_column(JSON)
    semantic_type: Mapped[str | None] = mapped_column(String(32))
    naming: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    pii_rule: Mapped[str | None] = mapped_column(String(16))  # mask | hash | drop；NULL=不敏感
    pii_pattern: Mapped[str | None] = mapped_column(String(255))

    __table_args__ = (
        UniqueConstraint(
            "snapshot_id", "table_name", "column_name", name="uq_prof_column_snapshot_col"
        ),
        Index("ix_prof_column_semantic", "snapshot_id", "semantic_type"),
        {"comment": "列级事实 + 脱敏规则"},
    )


class ProfEnum(Base):
    """枚举列的取值分布。值消歧的**唯一**来源（检索不得直连业务库读值）。"""

    __tablename__ = "prof_enum"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    snapshot_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("prof_snapshot.id", ondelete="CASCADE"), nullable=False
    )
    table_name: Mapped[str] = mapped_column(String(64), nullable=False)
    column_name: Mapped[str] = mapped_column(String(64), nullable=False)
    value: Mapped[str] = mapped_column(String(128), nullable=False)
    label: Mapped[str | None] = mapped_column(String(128))  # 从列注释挖出的中文标签
    freq: Mapped[int | None] = mapped_column(BigInteger)
    ratio: Mapped[float | None] = mapped_column(Numeric(6, 5))

    __table_args__ = (
        UniqueConstraint(
            "snapshot_id", "table_name", "column_name", "value", name="uq_prof_enum_value"
        ),
        Index("ix_prof_enum_col", "snapshot_id", "table_name", "column_name"),
        {"comment": "枚举取值分布；值消歧的唯一来源"},
    )


class ProfRelation(Base):
    """关系候选。**关系的唯一存放位置** —— 词典域不再存一份。

    这样就不存在"画像说 A→B、词典说 B→A"的矛盾；构建发布快照时物化进 content。
    """

    __tablename__ = "prof_relation"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    snapshot_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("prof_snapshot.id", ondelete="CASCADE"), nullable=False
    )
    child_table: Mapped[str] = mapped_column(String(64), nullable=False)
    child_column: Mapped[str] = mapped_column(String(64), nullable=False)
    parent_table: Mapped[str] = mapped_column(String(64), nullable=False)
    parent_column: Mapped[str] = mapped_column(String(64), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False, server_default=text("'inferred'"))
    inclusion_rate: Mapped[float | None] = mapped_column(Numeric(6, 5))
    uniqueness_rate: Mapped[float | None] = mapped_column(Numeric(6, 5))
    orphan_count: Mapped[int | None] = mapped_column(BigInteger)
    confidence: Mapped[float | None] = mapped_column(Numeric(5, 4))
    gate_result: Mapped[str] = mapped_column(String(16), nullable=False, server_default=text("'pass'"))
    reason: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        UniqueConstraint(
            "snapshot_id", "child_table", "child_column", "parent_table", "parent_column",
            name="uq_prof_relation_edge",
        ),
        Index("ix_prof_relation_child", "snapshot_id", "child_table", "child_column"),
        {"comment": "关系候选；关系的唯一存放位置"},
    )
