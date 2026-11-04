"""审计表只读（S9 验收③）

`lex_audit` 是"谁在什么时候改了什么"的唯一凭据。它一旦能被 UPDATE/DELETE，
整套追溯就没有证据价值 —— 而且这种破坏是静默的（数据看着还在，只是被改过）。

用数据库触发器守，而不是靠代码自律：
应用层能记得不写 UPDATE，但下一个人、下一次重构、或者一条手工 SQL 不一定记得。

Revision ID: a7c1f2b90d34
Revises: 15e7d35f34ac
"""

from __future__ import annotations

from alembic import op

revision = "a7c1f2b90d34"
down_revision = "15e7d35f34ac"
branch_labels = None
depends_on = None

TRIGGERS = {
    "trg_lex_audit_no_update": (
        "CREATE TRIGGER trg_lex_audit_no_update BEFORE UPDATE ON lex_audit "
        "FOR EACH ROW SIGNAL SQLSTATE '45000' "
        "SET MESSAGE_TEXT = 'lex_audit is append-only: UPDATE is forbidden'"
    ),
    "trg_lex_audit_no_delete": (
        "CREATE TRIGGER trg_lex_audit_no_delete BEFORE DELETE ON lex_audit "
        "FOR EACH ROW SIGNAL SQLSTATE '45000' "
        "SET MESSAGE_TEXT = 'lex_audit is append-only: DELETE is forbidden'"
    ),
}


def upgrade() -> None:
    for name, ddl in TRIGGERS.items():
        op.execute(f"DROP TRIGGER IF EXISTS {name}")
        op.execute(ddl)


def downgrade() -> None:
    for name in TRIGGERS:
        op.execute(f"DROP TRIGGER IF EXISTS {name}")
