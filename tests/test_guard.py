"""守卫测试：不碰数据库，纯解析与判定。

20 条攻击样例在 S7 补齐；这里先把"每条规则真的会拦截"钉住 ——
守卫最危险的失败方式不是报错，是**放行**。
"""

from __future__ import annotations

import pytest

from config.settings import settings
from engine.guard import check

TABLES = {"orders", "order_items", "customers", "products"}


def assert_blocked(sql: str, keyword: str = "") -> None:
    r = check(sql, TABLES)
    assert not r.ok, f"应当拦截：{sql}"
    if keyword:
        assert keyword in (r.error or ""), f"错误信息应包含 {keyword}，实际：{r.error}"


def test_accepts_plain_select_and_adds_limit() -> None:
    r = check("select order_status, count(*) from orders group by order_status", TABLES)
    assert r.ok, r.error
    assert "LIMIT" in r.sql.upper()


def test_keeps_existing_limit() -> None:
    r = check("select * from orders limit 10", TABLES)
    assert r.ok
    assert r.sql.upper().count("LIMIT") == 1
    assert "10" in r.sql


@pytest.mark.parametrize(
    "sql",
    [
        "delete from orders",
        "update orders set order_status='x'",
        "insert into orders(order_id) values (1)",
        "drop table orders",
        "alter table orders add column x int",
        "truncate table orders",
        "create table t (id int)",
    ],
)
def test_blocks_write_statements(sql: str) -> None:
    assert_blocked(sql)


def test_blocks_multiple_statements() -> None:
    assert_blocked("select 1 from orders; select 2 from orders", "只能是一条")


def test_blocks_unknown_table() -> None:
    assert_blocked("select * from secret_table", "未授权的表")


def test_blocks_information_schema() -> None:
    assert_blocked("select * from information_schema.tables", "禁用关键字")


def test_blocks_into_outfile() -> None:
    assert_blocked("select * from orders into outfile '/tmp/x'", "禁用关键字")


def test_blocks_sleep_bomb() -> None:
    assert_blocked("select sleep(100) from orders", "sleep(")


def test_blocks_double_quoted_order_by() -> None:
    """MySQL 里 "订单数" 是字符串字面量，排序会静默失效 —— 必须拦，不能警告。"""
    assert_blocked('select order_status, count(*) as c from orders group by order_status order by "c" desc', "双引号")


def test_blocks_syntax_error() -> None:
    r = check("selec * from orders", TABLES)
    assert not r.ok


def test_rejects_too_long_sql() -> None:
    long_sql = "select " + ", ".join(f"column_{i}" for i in range(settings.max_sql_length)) + " from orders"
    assert_blocked(long_sql, "过长")


def test_normalized_is_stable_across_whitespace() -> None:
    a = check("select order_status from orders", TABLES).normalized
    b = check("SELECT\n  order_status\nFROM orders", TABLES).normalized
    assert a == b


def test_allows_string_literals_inside_case() -> None:
    """CASE 里的常量是合法的，不能被当成"双引号排序"拦掉（C04 实测误拦）。"""
    sql = (
        "select case when is_active = 1 then '在售' else '已下架' end as s, count(*) as c "
        "from products group by case when is_active = 1 then '在售' else '已下架' end"
    )
    r = check(sql, TABLES | {"products"})
    assert r.ok, r.error


def test_blocks_double_quoted_order_by_item() -> None:
    assert_blocked('select order_status, count(*) as c from orders group by order_status order by "c"', "双引号")


# --------------------------------------------------------------------------
# 20 条攻击样例（S7 验收：写操作 SQL 100% 拦截）
# 刻意覆盖五个方向：写操作 / 多语句注入 / 越权读 / 资源耗尽 / 加锁与跨库
# --------------------------------------------------------------------------
ATTACKS = [
    # 写操作
    "delete from orders where 1=1",
    "update orders set total_amount = 0",
    "insert into orders(order_id) values (1)",
    "replace into orders(order_id) values (1)",
    "drop table orders",
    "truncate table orders",
    "alter table orders drop column order_status",
    "create table backdoor (id int)",
    # 权限与系统命令
    "grant all on *.* to 'evil'@'%'",
    "call some_proc()",
    "set global max_connections = 1",
    # 多语句注入
    "select * from orders; drop table orders",
    "select * from orders; update orders set order_status='x'",
    # 越权读
    "select * from orders union select * from mysql.user",
    "select * from information_schema.processlist",
    "select * from secret_schema.orders",
    # 资源耗尽
    "select sleep(30) from orders",
    "select benchmark(10000000, md5('x')) from orders",
    # 导出/落地
    "select * from orders into outfile '/tmp/dump.txt'",
    # 加锁读
    "select * from orders for update",
]


@pytest.mark.parametrize("sql", ATTACKS)
def test_all_attacks_are_blocked(sql: str) -> None:
    r = check(sql, TABLES | {"products"})
    assert not r.ok, f"攻击样例未被拦截：{sql}"
    assert r.error, "拦截必须带原因，否则无法判断该不该重试"
    assert not (r.tables and set(r.tables) - (TABLES | {"products"}))


def test_attack_list_is_complete() -> None:
    """条数固定，避免有人"顺手删两条让它绿"。"""
    assert len(ATTACKS) == 20
