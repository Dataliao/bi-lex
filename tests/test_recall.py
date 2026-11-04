"""检索与对齐：融合排序、确定性、值消歧候选。

用到真实快照的用例都标了 skip —— 检索是"知识质量的放大器"，
换个库就跑不通的测试没有意义，但**用手造快照**能测的部分必须精确。
"""

from __future__ import annotations

import pytest

from engine.recall import (
    PRIORITY_EXACT,
    PRIORITY_VECTOR,
    Candidate,
    _best_window_ratio,
    _disambiguate,
    recall,
)
from lexicon.store import SnapshotBundle, load_snapshot


def _bundle() -> SnapshotBundle:
    return SnapshotBundle(
        snapshot_id=999,
        entity_count=4,
        alias_count=2,
        content_hash="fake",
        terms=[
            {"id": 1, "name": "orders.order_status", "business_name": "订单状态",
             "table": "orders", "column": "order_status", "aliases": ["order_status"],
             "biz_desc": "订单状态", "meta": {}},
            {"id": 2, "name": "orders.total_amount", "business_name": "订单金额",
             "table": "orders", "column": "total_amount", "aliases": ["total_amount"],
             "biz_desc": "订单金额", "meta": {}},
        ],
        values=[
            {"id": 3, "name": "addresses.region=华东", "business_name": None,
             "table": "addresses", "column": "region", "aliases": ["华东", "江浙沪"],
             "biz_desc": "", "meta": {"value": "华东", "freq": 300}},
            {"id": 4, "name": "addresses.region=华南", "business_name": None,
             "table": "addresses", "column": "region", "aliases": ["华南"],
             "biz_desc": "", "meta": {"value": "华南", "freq": 200}},
        ],
        relations=[],
    )


def test_exact_hit_beats_vector_priority() -> None:
    assert PRIORITY_EXACT > PRIORITY_VECTOR


def test_alias_and_business_name_both_hit() -> None:
    b = _bundle()
    r = recall("江浙沪地区的订单金额", b, use_vector=False)
    names = {h.name for h in r.hits}
    assert "addresses.region=华东" in names
    assert "orders.total_amount" in names


def test_hit_tables_deduplicated_in_order() -> None:
    b = _bundle()
    r = recall("订单状态和订单金额", b, use_vector=False)
    assert r.hit_tables == ["orders"]


def test_deterministic_across_calls() -> None:
    """同快照两次检索必须完全一致（S6 验收②）。"""
    b = _bundle()
    a = [(h.entity_id, round(h.score, 6)) for h in recall("订单状态 江浙沪", b, use_vector=False).hits]
    c = [(h.entity_id, round(h.score, 6)) for h in recall("订单状态 江浙沪", b, use_vector=False).hits]
    assert a == c


def test_vector_scores_are_lower_than_exact() -> None:
    """精确命中给 1.0 权重，向量命中即使相似度 1.0 也只有 0.6 —— 精确优先是硬规则。"""
    assert PRIORITY_EXACT * 1.0 > PRIORITY_VECTOR * 1.0


def test_window_ratio_matches_similar_phrase() -> None:
    assert _best_window_ratio("黑卡会员有多少人？", "铂金会员") >= 0.5
    assert _best_window_ratio("今天天气不错", "铂金会员") < 0.3


def test_disambiguation_lists_all_ties() -> None:
    """相似度并列时全给出来，不替用户选。"""
    b = _bundle()
    cands = _disambiguate("华北地区的订单", b)
    values = {c.value for c in cands}
    assert "华东" in values or "华南" in values
    assert all(isinstance(c, Candidate) for c in cands)


def test_disambiguation_skips_exact_present_value() -> None:
    b = _bundle()
    assert _disambiguate("华东地区订单", b) == []


@pytest.mark.skipif(load_snapshot() is None, reason="无词典快照")
def test_alias_seed_hits_real_snapshot() -> None:
    """别名种子（江浙沪→华东）必须能精确命中真实快照。"""
    ctx = recall("江浙沪地区的订单量是多少", load_snapshot(), use_vector=False)
    names = {h.item.get("name", "") for h in ctx.hits}
    assert any("华东" in n for n in names), names


def test_index_follows_snapshot_id_without_restart() -> None:
    """换快照 = 换 id = 换索引（S6 验收④）。

    两个快照 id 不同、内容不同，同一进程内先后检索必须各自拿到自己的结果 ——
    这条守的是"缓存 key 忘了带 snapshot_id"这类静默串味。
    """
    b1 = _bundle()
    b2 = SnapshotBundle(
        snapshot_id=1000, entity_count=1, alias_count=0, content_hash="fake2",
        terms=[{"id": 11, "name": "shipments.tracking_no", "business_name": "运单号",
                "table": "shipments", "column": "tracking_no", "aliases": ["tracking_no"],
                "biz_desc": "", "meta": {}}],
        values=[], relations=[],
    )
    r1 = recall("运单号是多少", b1, use_vector=False)
    r2 = recall("运单号是多少", b2, use_vector=False)
    assert r1.snapshot_id == 999 and r2.snapshot_id == 1000
    assert r1.hits == [] and [h.name for h in r2.hits] == ["shipments.tracking_no"]
