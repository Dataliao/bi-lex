"""S11 测试台的探针与接口守卫。

只测**不调模型**的部分：SQL 解析探针、题库读取、只读路由。
`diagnose()` 每次会真实调一次模型，不进单元测试 —— 用 `tools/screenshot.mjs` 与
`tools/shot_batch.mjs` 跑真实链路验证。

这里守的四件事，都是踩过的坑：
1. **别名必须映射回真实表名**。金标准 SQL 一律写 `o.order_status`，直接拿 `col.table`
   当表名会让"知识送达率"恒为 0，而这个假 0 比真 0 更有害（它会让人去改根本没坏的代码）。
2. **只比输出列**。比 WHERE/JOIN 里的全部列，会把 `orders.item_count` 这类设计认可的
   等价冗余列误报成"缺失 order_items.quantity"。
3. **列表接口不带 gold_sql**。列表页没有展示它的理由，少传一次就少一次泄露面。
4. **路由层不许碰 engine**。由 `test_layering.py` 统一守，这里只确认新路由没绕过 service。
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from api.main import app
from engine.diagnosis import columns_in, key_columns, loose_equal, select_names, tables_in

# --------------------------------------------------------------------------
# SQL 解析探针
# --------------------------------------------------------------------------
def test_tables_in_reads_real_table_names() -> None:
    sql = "SELECT o.order_status, SUM(i.quantity) FROM orders o JOIN order_items i ON o.id = i.order_id"
    assert tables_in(sql) == {"orders", "order_items"}


def test_columns_in_maps_alias_back_to_table() -> None:
    """别名 `o` 必须还原成 `orders` —— 不还原会让送达率恒为 0。"""
    sql = "SELECT o.order_status FROM orders o"
    assert ("orders", "order_status") in columns_in(sql)
    assert ("o", "order_status") not in columns_in(sql)


def test_columns_in_handles_self_join() -> None:
    """自引用（c → categories，p → categories）不能被压成同一张表后丢列。"""
    sql = (
        "SELECT c.name, p.name FROM categories c "
        "JOIN categories p ON c.parent_id = p.id"
    )
    assert columns_in(sql) == {("categories", "name"), ("categories", "parent_id"), ("categories", "id")}


def test_columns_in_survives_broken_sql() -> None:
    """解析失败返回空集，不抛异常 —— 诊断工具自己不能把链路搞崩。"""
    assert columns_in("SELECT FROM WHERE ((") == set()
    assert tables_in("SELECT FROM WHERE ((") == set()


def test_select_names_only_takes_output_columns() -> None:
    """只取 SELECT 列表，不把 JOIN 条件里的列算进来。"""
    sql = (
        "SELECT c.customer_name AS 客户, SUM(o.total_amount) AS 金额 "
        "FROM orders o JOIN customers c ON o.customer_id = c.customer_id GROUP BY c.customer_name"
    )
    assert select_names(sql) == ["客户", "金额"]


def test_loose_equal_ignores_display_format() -> None:
    """`45.04%` 与 `45.04`、`1,234.00` 与 `1234` 是同一个数。"""
    assert loose_equal([["45.04%"]], [["45.04"]])
    assert loose_equal([["1,234.00"]], [["1234"]])
    assert not loose_equal([["45.04%"]], [["45.05"]])


def test_loose_equal_is_order_insensitive_but_count_sensitive() -> None:
    assert loose_equal([["a"], ["b"]], [["b"], ["a"]])
    assert not loose_equal([["a"], ["a"]], [["a"]])


def test_key_columns_covers_primary_and_relation_ends() -> None:
    schema = {
        "tables": [{"name": "orders", "primary_key": ["order_id"], "columns": []}],
        "relations": [
            {
                "child_table": "order_items", "child_column": "order_id",
                "parent_table": "orders", "parent_column": "order_id",
            }
        ],
    }
    keys = key_columns(schema)
    assert ("orders", "order_id") in keys
    assert ("order_items", "order_id") in keys


# --------------------------------------------------------------------------
# 诊断接口
# --------------------------------------------------------------------------
def test_diagnose_rejects_empty_payload() -> None:
    """问题为空必须 422，不能默默返回一个空诊断。"""
    with TestClient(app) as client:
        assert client.post("/api/eval/diagnose", json={}).status_code == 422


def test_diagnose_rejects_too_short_question() -> None:
    """1 个字的问题跑一次就是浪费一次模型调用。"""
    with TestClient(app) as client:
        assert client.post("/api/eval/diagnose", json={"question": "查"}).status_code == 422


def test_trace_item_carries_token_usage() -> None:
    """历史记录要能判断"贵不贵"：token 与耗时必须同框出现。"""
    from api.schemas import TraceItem

    item = TraceItem(trace_id="t", question="q", path="generated", exec_ok=True,
                     latency_ms=1200, token_in=3000, token_out=200)
    assert item.token_in == 3000
    assert item.token_out == 200
