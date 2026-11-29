"""系统表模型：画像 5 张 + 词典 5 张 + 运行 1 张，共 11 张。

两域的单向依赖是硬约定：**lex 可以读 prof，prof 永不引用 lex**。
（旧的 `column_profile.evidence_id → lex_evidence.id` 是反向依赖，已随精简一并移除。）

运行域只有 `query_trace` 一张：它既不引用 prof 也不引用 lex（`snapshot_id` 是值引用），
所以"删掉留痕表不会影响知识"这条性质仍然成立。
"""

from db.models.lex import (
    ENTITY_STATUSES,
    ENTITY_TYPES,
    RETRIEVABLE,
    Alias,
    Changeset,
    Entry,
    Evidence,
    Release,
)
from db.models.prof import (
    ProfColumn,
    ProfEnum,
    ProfRelation,
    ProfSnapshot,
    ProfSource,
)
from db.models.run import QueryTrace

__all__ = [
    "ProfSource",
    "ProfSnapshot",
    "ProfColumn",
    "ProfEnum",
    "ProfRelation",
    "Entry",
    "Alias",
    "Evidence",
    "Release",
    "Changeset",
    "QueryTrace",
    "ENTITY_TYPES",
    "ENTITY_STATUSES",
    "RETRIEVABLE",
    "ALL_TABLES",
]

ALL_TABLES = [
    ProfSource, ProfSnapshot, ProfColumn, ProfEnum, ProfRelation,
    Entry, Alias, Evidence, Release, Changeset, QueryTrace,
]
