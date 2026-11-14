"""运行侧 6 张表：在线留痕（query_trace / repair_log）、金标准、回放、评测。

这两条单向数据流的落点（计划 §2.3）：
    在线 --query_trace--> 离线
    离线 --signed snapshot--> 在线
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


class QueryTrace(Base, TimestampMixin):
    """一次问答的完整痕迹。演化回路的唯一原料。

    `path` 区分双路径（D9）：deterministic = 命中已确认 SQL，generated = 走模型生成。
    """

    __tablename__ = "query_trace"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    trace_id: Mapped[str] = mapped_column(String(36), nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_hash: Mapped[str | None] = mapped_column(String(64))
    path: Mapped[str] = mapped_column(String(16), nullable=False, server_default=text("'generated'"))
    snapshot_id: Mapped[int | None] = mapped_column(BigInteger)
    sql_text: Mapped[str | None] = mapped_column(Text)
    exec_ok: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("0"))
    error_type: Mapped[str | None] = mapped_column(String(32))
    row_count: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    token_in: Mapped[int | None] = mapped_column(Integer)
    token_out: Mapped[int | None] = mapped_column(Integer)
    hit_entity_ids: Mapped[list[int] | None] = mapped_column(JSON)
    repair_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    # 来源标记：把"谁发起的这次查询"记在痕迹上，否则回归题、随手问、pytest 的记录
    # 在 `recent_traces` 里搅成一锅粥，只能靠问题文本反查题库来猜。
    # 取值：api（前端自由提问）/ eval（题库诊断与评测）/ replay（离线回放）/ cli / test
    channel: Mapped[str] = mapped_column(String(16), nullable=False, server_default=text("'api'"))
    # 来源题号。自由提问为空；回归与诊断时必须写，前端据此区分"题库 / 自由"。
    qid: Mapped[str | None] = mapped_column(String(16))

    __table_args__ = (
        UniqueConstraint("trace_id", name="uq_query_trace_trace_id"),
        Index("ix_query_trace_created", "created_at"),
        Index("ix_query_trace_snapshot", "snapshot_id"),
        Index("ix_query_trace_channel", "channel"),
        Index("ix_query_trace_qid", "qid"),
    )


class RepairLog(Base):
    """修复动作必须全部留痕，且换值 100% 来自白名单（D7）。"""

    __tablename__ = "repair_log"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    trace_id: Mapped[str] = mapped_column(String(36), nullable=False)
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    error_type: Mapped[str] = mapped_column(String(32), nullable=False)
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    before_sql: Mapped[str | None] = mapped_column(Text)
    after_sql: Mapped[str | None] = mapped_column(Text)
    whitelist_hit: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("0"))
    detail: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=text("CURRENT_TIMESTAMP"))

    __table_args__ = (Index("ix_repair_log_trace", "trace_id"),)


class GoldQuestion(Base, TimestampMixin):
    """34 题种子（legacy34）+ 后续扩题（gold400）。金标准集与评估集必须分开存。"""

    __tablename__ = "gold_question"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    qid: Mapped[str] = mapped_column(String(16), nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    gold_sql: Mapped[str] = mapped_column(Text, nullable=False)
    expect_rows: Mapped[int | None] = mapped_column(Integer)
    dims: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    subset: Mapped[str | None] = mapped_column(String(32))
    equiv_min_tables: Mapped[int | None] = mapped_column(Integer)
    value_alias_required: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("0"))
    source_set: Mapped[str] = mapped_column(String(16), nullable=False, server_default=text("'legacy34'"))
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("1"))

    __table_args__ = (UniqueConstraint("qid", "source_set", name="uq_gold_question_qid_source_set"),)


class ReplayRun(Base):
    """一次定向回放。结论三级：reject / needs_review / accept。"""

    __tablename__ = "replay_run"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    changeset_id: Mapped[int | None] = mapped_column(BigInteger)
    base_snapshot_id: Mapped[int | None] = mapped_column(BigInteger)
    question_set: Mapped[str] = mapped_column(String(16), nullable=False, server_default=text("'legacy34'"))
    total: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    correct_before: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    correct_after: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    call_failed: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    verdict: Mapped[str | None] = mapped_column(String(16))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=text("CURRENT_TIMESTAMP"))

    __table_args__ = (Index("ix_replay_run_changeset", "changeset_id"),)


class ReplayItem(Base):
    __tablename__ = "replay_item"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    replay_run_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("replay_run.id", ondelete="CASCADE"), nullable=False
    )
    gold_question_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("gold_question.id", ondelete="CASCADE"), nullable=False
    )
    verdict_before: Mapped[str | None] = mapped_column(String(16))
    verdict_after: Mapped[str | None] = mapped_column(String(16))
    sql_before: Mapped[str | None] = mapped_column(Text)
    sql_after: Mapped[str | None] = mapped_column(Text)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=text("CURRENT_TIMESTAMP"))

    __table_args__ = (
        UniqueConstraint("replay_run_id", "gold_question_id", name="uq_replay_item_run_question"),
    )


class EvalRun(Base):
    """一次评测运行。`call_failed` 必须单列 —— 不剔除会把"没生成"算成"答错"（C9）。"""

    __tablename__ = "eval_run"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    config: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    question_set: Mapped[str] = mapped_column(String(16), nullable=False, server_default=text("'legacy34'"))
    question_set_sha: Mapped[str | None] = mapped_column(String(64))
    total: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    correct: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    call_failed: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    accuracy: Mapped[float | None] = mapped_column(Numeric(6, 4))
    token_total: Mapped[int | None] = mapped_column(BigInteger)
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=text("CURRENT_TIMESTAMP"))

    __table_args__ = (Index("ix_eval_run_created", "created_at"),)
