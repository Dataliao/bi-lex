"""运行侧 1 张表：`query_trace` 在线留痕。

这一张表承担两件事，所以没有拆成多张：

1. **可追溯**：每次问答的输入、SQL、结果规模、耗时、token、命中了哪些知识；
2. **挖掘的原料**：哪些问题反复失败、哪些命中的知识从来没被用上。

旧版这里还有 `repair_log` / `gold_question` / `replay_run` / `replay_item` / `eval_run` 五张表。
精简时一并删除，本次只恢复 `query_trace` —— 因为挖掘的入口是"人给的问题 + 正确 SQL"，
不依赖题库与回放。修复动作不再单独建表，挂在所属那一次问答的 `repairs` JSON 上：
原来那张表的主要消费者是自动信号通路，那条通路没有恢复。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from db.base import Base, TimestampMixin


class QueryTrace(Base, TimestampMixin):
    """一次问答的完整痕迹。

    `path` 区分双路径：`deterministic` = 命中已确认 SQL 直接执行，`generated` = 走模型生成。
    `channel` 区分来源：api（页面）/ cli / test / eval。没有它，
    "回归跑出来的记录"和"人随手问的记录"会搅在一起，只能靠问题文本反推。
    """

    __tablename__ = "query_trace"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    trace_id: Mapped[str] = mapped_column(String(36), nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_hash: Mapped[str | None] = mapped_column(String(64))
    path: Mapped[str] = mapped_column(String(16), nullable=False, server_default=text("'generated'"))
    # 这次问答用的是哪份发布快照。为空说明词典不可用 —— 这本身就是一条信号。
    snapshot_id: Mapped[int | None] = mapped_column(BigInteger)
    sql_text: Mapped[str | None] = mapped_column(Text)
    exec_ok: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("0"))
    error_type: Mapped[str | None] = mapped_column(String(32))
    error_message: Mapped[str | None] = mapped_column(Text)
    row_count: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    token_in: Mapped[int | None] = mapped_column(Integer)
    token_out: Mapped[int | None] = mapped_column(Integer)
    hit_entity_ids: Mapped[list[int] | None] = mapped_column(JSON)
    repair_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    # 修复动作明细（attempt / error_type / action / whitelist_hit）。旧版是单独的 repair_log 表，
    # 现在挂在所属问答上 —— 一次问答看一条记录就够，不需要再 JOIN。
    repairs: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON)
    insufficient: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("0"))
    prompt_chars: Mapped[int | None] = mapped_column(Integer)
    channel: Mapped[str] = mapped_column(String(16), nullable=False, server_default=text("'api'"))
    qid: Mapped[str | None] = mapped_column(String(16))

    __table_args__ = (
        UniqueConstraint("trace_id", name="uq_query_trace_trace_id"),
        Index("ix_query_trace_created", "created_at"),
        Index("ix_query_trace_channel", "channel"),
        Index("ix_query_trace_exec_ok", "exec_ok"),
    )
