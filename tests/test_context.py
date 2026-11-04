"""上下文装配测试：三件必须分开的事。

1. 结构块只放结构（注释不许整库铺进来，C1/C6）
2. 事实区与口径区物理分开（`biz_desc` 绝不能出现在口径区）
3. 召回为空要兜底整库（漏表比多给更致命）
"""

from __future__ import annotations

import pytest

from config.settings import settings
from engine.context import (
    DictionaryContext,
    render_dictionary,
    render_schema,
)
from lexicon.store import load_snapshot

SCHEMA = {
    "tables": [
        {
            "name": "orders", "comment": "订单", "rows": 5000, "primary_key": ["order_id"],
            "foreign_keys": [{"column": "customer_id", "ref_table": "customers", "ref_column": "customer_id"}],
            "columns": [
                {"name": "order_id", "type": "bigint", "comment": "订单ID"},
                {"name": "customer_id", "type": "bigint", "comment": "客户ID"},
                {"name": "total_amount", "type": "decimal(12,2)", "comment": "仅统计已付款订单"},
            ],
        },
        {
            "name": "customers", "comment": "客户", "rows": 1000, "primary_key": ["customer_id"],
            "foreign_keys": [],
            "columns": [{"name": "customer_id", "type": "bigint", "comment": "客户ID"}],
        },
        {
            "name": "products", "comment": "商品", "rows": 300, "primary_key": ["product_id"],
            "foreign_keys": [],
            "columns": [{"name": "product_id", "type": "bigint", "comment": "商品ID"}],
        },
    ]
}


def _ctx(tables: list[str]) -> DictionaryContext:
    return DictionaryContext(snapshot_id=1, hit_tables=tables)


def test_gate_closed_injects_all_tables(monkeypatch) -> None:
    monkeypatch.setattr(settings, "schema_prune_min_chars", 6000)
    text = render_schema(SCHEMA, _ctx(["orders"]))
    assert "products" in text and "customers" in text


def test_gate_zero_always_prunes(monkeypatch) -> None:
    monkeypatch.setattr(settings, "schema_prune_min_chars", 0)
    text = render_schema(SCHEMA, _ctx(["orders"]))
    assert "orders" in text and "customers" in text  # 出边父表保留
    assert "products" not in text


def test_gate_negative_never_prunes(monkeypatch) -> None:
    monkeypatch.setattr(settings, "schema_prune_min_chars", -1)
    text = render_schema(SCHEMA, _ctx(["orders"]))
    assert "products" in text


def test_empty_recall_falls_back_to_full_schema(monkeypatch) -> None:
    monkeypatch.setattr(settings, "schema_prune_min_chars", 0)
    text = render_schema(SCHEMA, DictionaryContext(snapshot_id=1, hit_tables=[]))
    assert "orders" in text and "products" in text


def test_schema_block_has_no_column_comments(monkeypatch) -> None:
    """整库铺注释正是旧系统净 −5 的做法。结构块里不许出现注释文本。"""
    monkeypatch.setattr(settings, "schema_prune_min_chars", -1)
    text = render_schema(SCHEMA, _ctx(["orders"]))
    assert "仅统计已付款订单" not in text


def test_dictionary_splits_facts_and_rules() -> None:
    ctx = DictionaryContext(
        snapshot_id=1,
        terms=[
            {"name": "orders.total_amount", "biz_desc": "订单金额", "usage_rule": None,
             "table": "orders", "column": "total_amount", "business_name": None, "aliases": []},
            {"name": "orders.paid_amount", "biz_desc": "实付金额",
             "usage_rule": "仅在用户明确说已付款时过滤 order_status", "table": "orders",
             "column": "paid_amount", "business_name": None, "aliases": []},
        ],
    )
    text = render_dictionary(ctx)
    facts_block, _, rules_block = text.partition("【筛选口径】")
    assert "订单金额" in facts_block
    assert "仅在用户明确说已付款时过滤" not in facts_block
    assert "仅在用户明确说已付款时过滤" in rules_block


def test_dictionary_empty_renders_nothing() -> None:
    assert render_dictionary(DictionaryContext(snapshot_id=1)) == ""


def test_value_block_quotes_stored_value() -> None:
    ctx = DictionaryContext(
        snapshot_id=1,
        values=[{"name": "orders.order_status=已完成", "table": "orders", "column": "order_status",
                 "meta": {"value": "已完成", "freq": 120}, "biz_desc": "订单已完成", "aliases": []}],
    )
    text = render_dictionary(ctx)
    assert "'已完成'" in text
    assert "120" in text


@pytest.mark.skipif(load_snapshot() is None, reason="词典快照尚未生成")
def test_retrieve_from_real_snapshot_hits_orders() -> None:
    from engine.context import retrieve

    ctx = retrieve("各订单状态下的商品购买件数分别是多少？")
    assert ctx.snapshot_id > 0
    names = {t["name"] for t in ctx.terms}
    assert any(n.startswith("orders.") for n in names), names
