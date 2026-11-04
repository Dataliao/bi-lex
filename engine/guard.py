"""守卫：生成的 SQL 在碰数据库之前必须过的关。

只读是**三层**，这里只是第 1 层（解析 + 白名单 + 强制 LIMIT），
第 2 层是只读事务（`db.session.readonly_business_conn`），
第 3 层是语句超时（`engine/execute.py`）。任何一层单独都不够 —— C8。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

from config.settings import settings
from telemetry.logger import get_logger

log = get_logger(__name__)

DIALECT = "mysql"
FORBIDDEN_KEYWORDS = (
    "into outfile", "into dumpfile", "load_file", "sleep(", "benchmark(",
    "information_schema", "mysql.", "performance_schema", "sys.",
    # 加锁读在只读事务里必被拒，但在这里先拦掉更清楚：它本来就不是"查数"该做的事
    "for update", "lock in share mode",
)
ALLOWED_ROOTS = (exp.Select, exp.Union)


@dataclass
class GuardResult:
    ok: bool
    sql: str
    normalized: str
    error: str | None = None
    tables: list[str] | None = None


def check(sql: str, allowed_tables: set[str]) -> GuardResult:
    if not sql or not sql.strip():
        return GuardResult(False, sql, "", "空 SQL")

    if len(sql) > settings.max_sql_length:
        return GuardResult(False, sql, "", f"SQL 过长（{len(sql)} > {settings.max_sql_length}）")

    lowered = sql.lower()
    for kw in FORBIDDEN_KEYWORDS:
        if kw in lowered:
            return GuardResult(False, sql, "", f"包含禁用关键字：{kw}")

    try:
        statements = sqlglot.parse(sql, read=DIALECT)
    except ParseError as exc:
        return GuardResult(False, sql, "", f"SQL 语法无法解析：{exc}")

    statements = [s for s in statements if s is not None]
    if len(statements) != 1:
        return GuardResult(False, sql, "", f"必须且只能是一条语句，实际 {len(statements)} 条")

    tree = statements[0]
    if not isinstance(tree, ALLOWED_ROOTS):
        return GuardResult(False, sql, "", f"只允许 SELECT，实际是 {type(tree).__name__}")

    bad_literal = _double_quoted_in_order(tree)
    if bad_literal:
        return GuardResult(
            False, sql, "",
            "ORDER BY / GROUP BY 里出现双引号字符串（MySQL 会把 \"x\" 当字符串字面量，排序会静默失效）。"
            "请改用反引号或不加引号。",
        )

    # 库名限定必须拦：`secret_schema.orders` 的 table.name 也叫 orders，
    # 只比对 name 会放行 —— 这一条曾真的漏过（攻击样例实测）。
    qualified = sorted(
        f"{t.db}.{t.name}" for t in tree.find_all(exp.Table) if t.db
    )
    if qualified:
        return GuardResult(
            False, sql, "",
            f"禁止库名限定的表：{qualified}。只能查询当前库的表，且不写库名前缀。",
        )

    tables = {t.name for t in tree.find_all(exp.Table) if t.name}
    unknown = sorted(t for t in tables if t not in allowed_tables)
    if unknown:
        return GuardResult(False, sql, "", f"使用了未授权的表：{unknown}")

    limited = tree
    if isinstance(tree, exp.Select) and tree.args.get("limit") is None:
        limited = tree.limit(settings.max_rows)
    elif isinstance(tree, exp.Union) and tree.args.get("limit") is None:
        limited = tree.limit(settings.max_rows)

    safe_sql = limited.sql(dialect=DIALECT)
    return GuardResult(
        True, safe_sql, _normalize(limited), None, sorted(tables)
    )


def _double_quoted_in_order(tree: exp.Expression) -> bool:
    """只拦"排序/分组项本身就是双引号字符串"这一种情况。

    ⚠️ 不能遍历子树找字符串字面量：`GROUP BY CASE WHEN x=1 THEN '在售' END` 里的
    `'在售'` 是合法常量，曾被误拦（实测 C04 因此被判执行失败）。
    真正静默失效的是 `ORDER BY "订单数"` —— 顶层项是字面量，MySQL 当常量排序，不报错。
    """
    for ordered in tree.find_all(exp.Ordered):
        if isinstance(ordered.this, exp.Literal) and ordered.this.is_string:
            return True
    for group in tree.find_all(exp.Group):
        for item in group.expressions:
            if isinstance(item, exp.Literal) and item.is_string:
                return True
    return False


def _normalize(tree: exp.Expression) -> str:
    """归一化文本：用于"两次运行 SQL 是否一致"的比对，避免空白/大小写造成假不一致。"""
    return tree.sql(dialect=DIALECT, normalize=True, comments=False)


def allowed_tables(schema: dict[str, Any]) -> set[str]:
    return {t["name"] for t in schema.get("tables", [])}
