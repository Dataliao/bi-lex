"""画像侧 7 张表（M1 + M2）：采集 → 事实 → 证据 → 关系候选。

L1 采集 / L2 事实 / L3 证据 / L4 服务 四层的落库位置：
- L1 → `data_source` / `profile_run` / `schema_snapshot`
- L2 → `column_profile` / `enum_profile`
- L3 → 证据在 `lex_evidence`（与词典共用），画像表只存 `evidence_id` 指针
- L4 → 无表，是 `profile/service.py` 的读接口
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


class DataSource(Base, TimestampMixin):
    """单库场景只有一行，但表结构保留 —— 换库是配置动作，不是改代码。"""

    __tablename__ = "data_source"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    dialect: Mapped[str] = mapped_column(String(16), nullable=False)
    uri_secret: Mapped[str] = mapped_column(Text, nullable=False)  # 加密后的 URI，禁止明文
    db_identity: Mapped[str] = mapped_column(String(200), nullable=False)
    is_readonly: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("1"))
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default=text("'active'"))

    __table_args__ = (UniqueConstraint("db_identity", name="uq_data_source_db_identity"),)


class ProfileRun(Base, TimestampMixin):
    __tablename__ = "profile_run"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    data_source_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("data_source.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default=text("'running'"))
    started_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=text("CURRENT_TIMESTAMP"))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    stats: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    error: Mapped[str | None] = mapped_column(Text)


class SchemaSnapshot(Base):
    """结构快照：表 / 列 / 类型 / 主外键 / 索引 / 注释 / 字符集。"""

    __tablename__ = "schema_snapshot"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    profile_run_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("profile_run.id", ondelete="CASCADE"), nullable=False
    )
    content: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    table_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    column_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    fk_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=text("CURRENT_TIMESTAMP"))

    __table_args__ = (Index("ix_schema_snapshot_hash", "content_hash"),)


class ColumnProfile(Base, TimestampMixin):
    """L2 事实层：空值率、基数、极值、样例值、类型语义、命名特征六类。"""

    __tablename__ = "column_profile"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    schema_snapshot_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("schema_snapshot.id", ondelete="CASCADE"), nullable=False
    )
    table_name: Mapped[str] = mapped_column(String(64), nullable=False)
    column_name: Mapped[str] = mapped_column(String(64), nullable=False)
    data_type: Mapped[str] = mapped_column(String(64), nullable=False)
    null_rate: Mapped[float | None] = mapped_column(Numeric(6, 5))
    distinct_count: Mapped[int | None] = mapped_column(BigInteger)
    min_value: Mapped[str | None] = mapped_column(String(255))
    max_value: Mapped[str | None] = mapped_column(String(255))
    sample_values: Mapped[list[Any] | None] = mapped_column(JSON)
    semantic_type: Mapped[str | None] = mapped_column(String(32))
    naming_features: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    evidence_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("lex_evidence.id", ondelete="SET NULL")
    )

    __table_args__ = (
        UniqueConstraint(
            "schema_snapshot_id", "table_name", "column_name",
            name="uq_column_profile_snapshot_table_column",
        ),
    )


class EnumProfile(Base, TimestampMixin):
    """枚举列的取值分布。值消歧的**唯一**来源（检索不得直连业务库读值）。"""

    __tablename__ = "enum_profile"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    schema_snapshot_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("schema_snapshot.id", ondelete="CASCADE"), nullable=False
    )
    table_name: Mapped[str] = mapped_column(String(64), nullable=False)
    column_name: Mapped[str] = mapped_column(String(64), nullable=False)
    value: Mapped[str] = mapped_column(String(128), nullable=False)
    label: Mapped[str | None] = mapped_column(String(128))
    freq: Mapped[int | None] = mapped_column(BigInteger)
    ratio: Mapped[float | None] = mapped_column(Numeric(6, 5))
    evidence_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("lex_evidence.id", ondelete="SET NULL")
    )

    __table_args__ = (
        UniqueConstraint(
            "schema_snapshot_id", "table_name", "column_name", "value",
            name="uq_enum_profile_snapshot_col_value",
        ),
    )


class RelationCandidate(Base, TimestampMixin):
    """关系候选三闸：包含度 / 唯一性互补 / 竞争唯一性。

    防假边：孤儿值 >0 拒、distinct=0 拒、多父表并列全弃并告警。
    """

    __tablename__ = "relation_candidate"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    schema_snapshot_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("schema_snapshot.id", ondelete="CASCADE"), nullable=False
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
        Index("ix_relation_candidate_child", "child_table", "child_column"),
    )


class SensitiveRule(Base, TimestampMixin):
    """采集期即脱敏（S3 验收③：日志抽查无明文取值）。"""

    __tablename__ = "sensitive_rule"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    table_name: Mapped[str] = mapped_column(String(64), nullable=False)
    column_name: Mapped[str] = mapped_column(String(64), nullable=False)
    rule_type: Mapped[str] = mapped_column(String(16), nullable=False, server_default=text("'mask'"))
    pattern: Mapped[str | None] = mapped_column(String(255))
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("1"))

    __table_args__ = (
        UniqueConstraint("table_name", "column_name", name="uq_sensitive_rule_table_column"),
    )
