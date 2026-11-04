"""Prompt 分层测试：顺序、边界、以及"别再堆规则"这条教训的守卫。

旧系统把列注释整库铺进 Prompt，净 −5 题（C1）；把第 10 条规则加进去也没能再提分
（25→31 是规则 5/7/8/9 那次拿到的）。所以这里钉两件事：
- 结构块里**不能有列注释**；
- 规则条数**锁定在 9 条**，要加先说明它修哪道题。
"""

from __future__ import annotations

import re
from datetime import date

from engine.context import DictionaryContext, render_dictionary, render_schema
from engine.generate import DIALECT_RULES, SYSTEM_RULES, build_messages, extract_sql, measure_layers

SCHEMA = {
    "tables": [
        {
            "name": "orders", "comment": "订单主表", "rows": 100,
            "primary_key": ["order_id"],
            "columns": [
                {"name": "order_id", "type": "int", "comment": "订单ID"},
                {"name": "order_status", "type": "varchar", "comment": "订单状态：待付款/已付款"},
                {"name": "total_amount", "type": "decimal", "comment": "累计消费金额；仅统计已付款订单"},
            ],
        }
    ],
    "relations": [],
}


def _ctx() -> DictionaryContext:
    return DictionaryContext(
        snapshot_id=1,
        terms=[
            {"id": 1, "name": "orders.order_status", "business_name": "订单状态",
             "table": "orders", "column": "order_status", "aliases": [],
             "biz_desc": "订单状态：待付款/已付款", "usage_rule": None, "meta": {}},
        ],
        values=[
            {"id": 2, "name": "orders.order_status=已付款", "table": "orders",
             "column": "order_status", "aliases": ["已妥投"], "biz_desc": "",
             "meta": {"value": "已付款", "freq": 10}},
        ],
        hit_tables=["orders"],
    )


def test_system_rules_are_locked_at_nine() -> None:
    numbers = [
        int(m.group(1)) for line in SYSTEM_RULES.splitlines()
        if (m := re.match(r"^(\d+)\. ", line))
    ]
    assert numbers == list(range(1, 10)), f"规则条数变了：{numbers}。加规则前先说明它修哪道题"


def test_dialect_rules_are_separate_from_system_rules() -> None:
    """方言知识单独一层，才能"换库只换这一层"（C10）。"""
    assert SYSTEM_RULES.strip() != DIALECT_RULES.strip()
    assert "MySQL" in DIALECT_RULES
    assert "ONLY_FULL_GROUP_BY" in DIALECT_RULES
    assert "ONLY_FULL_GROUP_BY" not in SYSTEM_RULES


def test_schema_block_has_no_column_comments() -> None:
    block = render_schema(SCHEMA, _ctx())
    assert "orders" in block
    assert "仅统计已付款订单" not in block, "口径话术绝不能进结构块（C1，旧系统净 −5）"
    assert "订单状态：待付款/已付款" not in block


def test_facts_and_rules_are_rendered_in_separate_blocks() -> None:
    ctx = _ctx()
    ctx.terms[0]["usage_rule"] = "只统计已付款订单时使用"
    text = render_dictionary(ctx)
    facts_at = text.index("【字段说明】")
    rules_at = text.index("【筛选口径】")
    assert facts_at < rules_at
    assert text[facts_at:rules_at].count("只统计已付款订单时使用") == 0


def test_message_order_is_schema_then_knowledge_then_time_then_question() -> None:
    messages = build_messages("上月各订单状态有多少订单？", SCHEMA, _ctx(), today=date(2026, 11, 4))
    assert messages[0]["role"] == "system"
    user = messages[1]["content"]
    assert user.index("【可用表结构】") < user.index("【字段说明】")
    assert user.index("【字段说明】") < user.index("【时间基准】")
    assert user.index("【时间基准】") < user.index("【问题】")
    assert "2026-10-01" in user, "相对时间必须换算成绝对区间"""


def test_few_shot_is_absent_by_default() -> None:
    """默认不放示例 —— 拿 gold_question 当示例就是数据泄漏。"""
    user = build_messages("各订单状态有多少订单？", SCHEMA, _ctx())[1]["content"]
    assert "【示例】" not in user


def test_few_shot_can_be_injected_explicitly() -> None:
    user = build_messages(
        "各订单状态有多少订单？", SCHEMA, _ctx(), few_shot=[("示例问题", "SELECT 1")]
    )[1]["content"]
    assert "【示例】" in user and "SELECT 1" in user


def test_error_feedback_block_only_on_retry() -> None:
    first = build_messages("q", SCHEMA, _ctx())[1]["content"]
    assert "错误反馈" not in first
    retry = build_messages("q", SCHEMA, _ctx(), history=["unknown column x"])[1]["content"]
    assert "错误反馈" in retry and "unknown column x" in retry


def test_measure_layers_reports_both_sides() -> None:
    layers = measure_layers(build_messages("q", SCHEMA, _ctx()))
    assert layers["system_rules"] > 0 and layers["dialect_rules"] > 0
    assert any(k.startswith("user:") for k in layers)


def test_extract_sql_strips_fence_and_trailing_semicolon() -> None:
    assert extract_sql("```sql\nSELECT 1;\n```") == "SELECT 1"
    assert extract_sql("好的，以下是查询：\nSELECT 1") == "SELECT 1"
    assert extract_sql("-- INSUFFICIENT_INFO: 缺时间") == "-- INSUFFICIENT_INFO"
