"""db 包：声明基类、21 张表模型、引擎与会话。"""

from db.base import Base, TimestampMixin
from db.models import (  # noqa: F401  确保 alembic autogenerate 能看到全部表
    ColumnProfile,
    DataSource,
    EnumProfile,
    EvalRun,
    GoldQuestion,
    LexAlias,
    LexAudit,
    LexChangeset,
    LexEntity,
    LexEvidence,
    LexPointer,
    LexSnapshot,
    LexVersion,
    ProfileRun,
    QueryTrace,
    RelationCandidate,
    RepairLog,
    ReplayItem,
    ReplayRun,
    SchemaSnapshot,
    SensitiveRule,
)

__all__ = [
    "Base",
    "TimestampMixin",
    "ALL_TABLES",
]

ALL_TABLES = [
    LexEntity, LexAlias, LexEvidence, LexVersion,
    LexChangeset, LexSnapshot, LexPointer, LexAudit,
    DataSource, ProfileRun, SchemaSnapshot, ColumnProfile,
    EnumProfile, RelationCandidate, SensitiveRule,
    QueryTrace, RepairLog, GoldQuestion, ReplayRun, ReplayItem, EvalRun,
]
