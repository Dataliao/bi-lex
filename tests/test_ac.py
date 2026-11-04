"""AC 自动机：长串优先、同条目去重、数字枚举不误伤。"""

from __future__ import annotations

from lexicon.ac import Automaton


def _ac(pairs):
    ac = Automaton()
    for pattern, eid in pairs:
        ac.add(pattern, weight=1.0, entity_id=eid, entity_type="term")
    ac.build()
    return ac


def test_longest_match_wins_at_same_end() -> None:
    """同一结束位置只留最长的那个：命中"订单状态"时不该再冒出"订单"。"""
    ac = _ac([("订单", 1), ("订单状态", 2)])
    hits = ac.scan("按订单状态分组")
    assert [h.pattern for h in hits] == ["订单状态"]


def test_multiple_entities_matched() -> None:
    ac = _ac([("订单状态", 1), ("会员等级", 2)])
    hits = ac.scan("按订单状态和会员等级统计")
    assert {h.pattern for h in hits} == {"订单状态", "会员等级"}


def test_same_entity_keeps_longest_hit() -> None:
    ac = _ac([("华东", 7), ("华东地区", 7)])
    hits = ac.scan("华东地区的订单")
    assert len(hits) == 1
    assert hits[0].pattern == "华东地区"


def test_fragment_inside_longer_match_is_dropped() -> None:
    """`金额` 落在 `实付金额` 的区间里 → 丢弃。碎片只会给检索送噪声。"""
    ac = _ac([("金额", 1), ("实付金额", 2)])
    hits = ac.scan("实付金额是多少")
    assert {h.pattern for h in hits} == {"实付金额"}


def test_no_match_on_unrelated_text() -> None:
    ac = _ac([("订单状态", 1)])
    assert ac.scan("今天天气不错") == []


def test_positions_are_correct() -> None:
    ac = _ac([("订单", 1)])
    hit = ac.scan("查订单")[0]
    assert (hit.start, hit.end) == (1, 3)


def test_empty_automaton_is_safe() -> None:
    ac = Automaton()
    ac.build()
    assert ac.scan("随便一句话") == []
