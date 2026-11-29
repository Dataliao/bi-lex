"""挖掘校验的三道闸 —— 纯函数，不碰库、不调模型。

这三条是"模型会编"的唯一自动防线，所以每条都配一个反例：

1. 编出来的字段（`orders.nonsense`）必须被挡；
2. 口径里混进 `WHERE status = 4` 必须被挡 —— 那是自然语言区，不是 SQL 区；
3. 字段描述整句出现在口径里必须被挡 —— C1 那个"净 −5 题"的原始形态。

反例比正例重要：正例过了只说明"没拦错"，反例过了才说明"确实拦住了"。
"""

from __future__ import annotations

from engine.mining.validate import apply

KNOWN = {
    "orders": {"order_id", "channel", "order_status", "paid_amount", "total_amount"},
    "customers": {"customer_id", "member_level", "region"},
}


def test_valid_three_kinds_pass() -> None:
    result = apply(
        {
            "terms": [{"name": "orders.paid_amount", "biz_desc": "累计支付金额", "confidence": 0.9}],
            "synonyms": [{"term": "orders.paid_amount", "alias": "实付金额"}],
            "rules": [{"target": "orders.paid_amount", "usage_rule": "统计实际收入时用实付金额"}],
        },
        KNOWN,
    )
    assert {c.kind for c in result.accepted} == {"term", "synonym", "rule"}
    assert not result.dropped


def test_hallucinated_column_is_dropped() -> None:
    result = apply({"terms": [{"name": "orders.nonsense", "biz_desc": "编出来的字段"}]}, KNOWN)
    assert not result.accepted
    assert result.dropped and "不存在" in result.dropped[0]["reason"]


def test_unknown_table_is_dropped() -> None:
    result = apply({"terms": [{"name": "cart_items.quantity", "biz_desc": "购物车件数"}]}, KNOWN)
    assert not result.accepted


def test_bare_column_requires_unique_owner() -> None:
    """只给列名时，只有在恰好一张表有这个列时才认 —— 猜表会把模型引到错误的列上。"""
    ok = apply({"terms": [{"name": "paid_amount", "biz_desc": "支付金额"}]}, KNOWN)
    assert ok.accepted and ok.accepted[0].target == "orders.paid_amount"

    # 两张表都有 customer_id：歧义，丢弃
    ambiguous = apply(
        {"terms": [{"name": "customer_id", "biz_desc": "客户标识"}]},
        {"a": {"customer_id"}, "b": {"customer_id"}},
    )
    assert not ambiguous.accepted


def test_rule_with_sql_fragment_is_dropped() -> None:
    result = apply(
        {"rules": [{"target": "orders.order_status", "usage_rule": "统计时 where status = 4 要排除"}]},
        KNOWN,
    )
    assert not result.accepted
    assert "SQL" in result.dropped[0]["reason"]


def test_rule_with_equals_sign_is_dropped() -> None:
    """不必等到整句 SQL：一个 `=` 就说明这是 SQL 片段。"""
    result = apply(
        {"rules": [{"target": "orders.channel", "usage_rule": "channel = 天猫 时才算线上"}]},
        KNOWN,
    )
    assert not result.accepted


def test_desc_leaking_into_rule_is_dropped() -> None:
    """C1：字段描述被当成口径。描述整句出现在口径里，这条口径不可信。"""
    desc = "订单状态，取值 1 到 6 依次表示待付款到已退款"
    result = apply(
        {
            "terms": [{"name": "orders.order_status", "biz_desc": desc}],
            "rules": [{"target": "orders.order_status", "usage_rule": f"{desc}，统计时按这个过滤"}],
        },
        KNOWN,
    )
    kinds = [c.kind for c in result.accepted]
    assert "rule" not in kinds
    assert any("C1" in d["reason"] for d in result.dropped)


def test_alias_equal_to_column_is_dropped() -> None:
    result = apply({"synonyms": [{"term": "orders.channel", "alias": "channel"}]}, KNOWN)
    assert not result.accepted


def test_single_char_alias_is_dropped() -> None:
    result = apply({"synonyms": [{"term": "orders.channel", "alias": "渠"}]}, KNOWN)
    assert not result.accepted


def test_empty_output_is_reported_not_silently_ok() -> None:
    """空产出是合法结果，但必须留下一条可读原因 —— 否则调用方无法区分"没挖到"与"忘了跑"。"""
    result = apply({}, KNOWN)
    assert not result.accepted
    assert result.dropped and "空产出" in result.dropped[0]["reason"]
