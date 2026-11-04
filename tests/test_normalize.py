"""归一化测试：全部纯函数，不连库不调模型。

时间换算这块特别值得钉死 —— 月末、跨年、闰年这些边界一旦算错，
表现不是报错，而是"数字差一点"，最难发现。
"""

from __future__ import annotations

from datetime import date

from engine.normalize import (
    extract_time_range,
    normalize_question,
    question_hash,
    render_time_block,
    to_halfwidth,
    unit_hints,
)

TODAY = date(2026, 11, 4)  # 周三


def test_halfwidth_converts_fullwidth_digits_and_punct() -> None:
    assert to_halfwidth("２０２６年，订单数：１００") == "2026年,订单数:100"


def test_normalize_strips_punct_space_and_case() -> None:
    a = normalize_question("  各订单状态下的订单数是多少？ ")
    b = normalize_question("各订单状态下的订单数是多少")
    assert a == b
    assert " " not in a and "？" not in a


def test_normalize_merges_declared_synonyms_only() -> None:
    assert normalize_question("订单量") == normalize_question("订单数")
    # 不合并的不能被合并（"用户"≠"客户"）
    assert normalize_question("用户数") != normalize_question("客户数")


def test_question_hash_is_stable_and_punct_insensitive() -> None:
    assert question_hash("订单数是多少？") == question_hash("订单数是多少")
    assert question_hash("订单数是多少") != question_hash("客户数是多少")


def test_month_range_boundaries() -> None:
    this_month = extract_time_range("本月订单数", TODAY)
    assert (this_month.start, this_month.end) == (date(2026, 11, 1), date(2026, 12, 1))

    last_month = extract_time_range("上个月的订单数", TODAY)
    assert (last_month.start, last_month.end) == (date(2026, 10, 1), date(2026, 11, 1))


def test_month_range_crosses_year() -> None:
    jan = date(2027, 1, 15)
    prev = extract_time_range("上月订单数", jan)
    assert (prev.start, prev.end) == (date(2026, 12, 1), date(2027, 1, 1))


def test_quarter_range() -> None:
    q = extract_time_range("本季度销售额", TODAY)
    assert (q.start, q.end) == (date(2026, 10, 1), date(2027, 1, 1))
    prev = extract_time_range("上季度销售额", TODAY)
    assert (prev.start, prev.end) == (date(2026, 7, 1), date(2026, 10, 1))


def test_quarter_range_crosses_year() -> None:
    prev = extract_time_range("上季度销售额", date(2027, 2, 10))
    assert (prev.start, prev.end) == (date(2026, 10, 1), date(2027, 1, 1))


def test_recent_days_is_inclusive_of_today() -> None:
    r = extract_time_range("最近7天的订单", TODAY)
    assert (r.start, r.end) == (date(2026, 10, 29), date(2026, 11, 5))
    assert (r.end - r.start).days == 7


def test_week_range_starts_monday() -> None:
    r = extract_time_range("本周订单数", TODAY)
    assert r.start == date(2026, 11, 2)  # 周一
    assert (r.end - r.start).days == 7

    prev = extract_time_range("上周订单数", TODAY)
    assert prev.start == date(2026, 10, 26)


def test_year_range() -> None:
    y = extract_time_range("今年销售额", TODAY)
    assert (y.start, y.end) == (date(2026, 1, 1), date(2027, 1, 1))
    last = extract_time_range("去年销售额", TODAY)
    assert (last.start, last.end) == (date(2025, 1, 1), date(2026, 1, 1))


def test_vague_time_words_return_none() -> None:
    """抽不到就不猜 —— 模糊说法一律交给模型/澄清，不要注入错误区间。"""
    assert extract_time_range("最近的订单", TODAY) is None
    assert extract_time_range("各订单状态的订单数", TODAY) is None
    assert extract_time_range("近0天", TODAY) is None


def test_time_condition_is_half_open() -> None:
    r = extract_time_range("上月订单数", TODAY)
    sql = r.condition("order_time")
    assert sql == "order_time >= '2026-10-01' AND order_time < '2026-11-01'"


def test_unit_hints() -> None:
    assert any("10000" in h for h in unit_hints("金额超过 3 万元的订单"))
    assert unit_hints("订单数是多少") == []


def test_time_block_is_absent_when_question_has_no_time() -> None:
    """没有相对时间就不注入 —— 别去动 32 道本来不需要它的题（C1 的形态）。"""
    assert render_time_block("各订单状态的订单数", TODAY) == ""
    assert "时间基准" in render_time_block("各订单状态的订单数", TODAY, always=True)


def test_time_block_contains_absolute_range() -> None:
    block = render_time_block("上月订单数", TODAY)
    assert "2026-11-04" in block
    assert "2026-10-01" in block and "2026-11-01" in block
    assert "时间基准" in block


def test_time_block_contains_unit_hint() -> None:
    block = render_time_block("金额超过 3 万元的订单", TODAY)
    assert "10000" in block
