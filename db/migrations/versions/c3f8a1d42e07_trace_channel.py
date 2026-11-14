"""query_trace 加来源标记 channel / qid

Revision ID: c3f8a1d42e07
Revises: a7c1f2b90d34
Create Date: 2026-11-08 11:32:00.000000

为什么加这两列：
`recent_traces` 把回归题、前端自由提问、pytest 打的记录混在一起返回，
前端只能靠"问题文本是否等于某道题库题"来反查来源 —— 那是猜，不是判断。
`channel` 说明谁发起的，`qid` 说明是哪道题，两个问题分开回答。

`channel` 给 server_default='api' 是**向后兼容的选择**：存量记录无法追溯谁发起的，
一律当作用户提问处理比留空更安全（留空会让筛选逻辑多一条 NULL 分支）。
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "c3f8a1d42e07"
down_revision: Union[str, Sequence[str], None] = "a7c1f2b90d34"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "query_trace",
        sa.Column("channel", sa.String(length=16), nullable=False, server_default=sa.text("'api'")),
    )
    op.add_column("query_trace", sa.Column("qid", sa.String(length=16), nullable=True))
    op.create_index("ix_query_trace_channel", "query_trace", ["channel"])
    op.create_index("ix_query_trace_qid", "query_trace", ["qid"])


def downgrade() -> None:
    op.drop_index("ix_query_trace_qid", table_name="query_trace")
    op.drop_index("ix_query_trace_channel", table_name="query_trace")
    op.drop_column("query_trace", "qid")
    op.drop_column("query_trace", "channel")
