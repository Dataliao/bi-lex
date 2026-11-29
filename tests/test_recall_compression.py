"""检索的三处修补：中文压缩扫描、表级条目、关联边按表拉入。

这三个行为都是"召回为空 → 模型认输"那批题的直接原因，
所以测试只锁**可判定的事实**（命中/不命中、边有没有进来），不锁具体分数。
"""

from __future__ import annotations

from engine.recall import (
    COMPRESS_MIN_SPAN,
    MAX_EDGES_PER_TABLE,
    _compressed_variants,
    _compress,
    recall,
)
from lexicon.store import SnapshotBundle
from lexicon.vector import _documents


def _bundle(terms=None, values=None, relations=None) -> SnapshotBundle:
    return SnapshotBundle(
        snapshot_id=998,
        entity_count=len(terms or []),
        alias_count=0,
        content_hash="fake-compress",
        terms=terms or [],
        values=values or [],
        relations=relations or [],
    )


def _cat_terms() -> list[dict]:
    return [
        # 表级条目：没有 column
        {"id": 1, "name": "categories", "business_name": "商品分类",
         "table": "categories", "column": None, "aliases": ["categories", "商品分类"],
         "biz_desc": "商品分类表（两级，自关联）", "meta": {}},
        {"id": 2, "name": "categories.level", "business_name": "层级",
         "table": "categories", "column": "level", "aliases": ["level", "一级分类", "二级分类"],
         "biz_desc": "层级：1=一级分类，2=二级分类", "meta": {}},
        {"id": 3, "name": "order_items.subtotal", "business_name": "行小计",
         "table": "order_items", "column": "subtotal", "aliases": ["subtotal"],
         "biz_desc": "行小计（元）", "meta": {}},
    ]


# ---------------------------------------------------------------- 压缩扫描
def test_compress_strips_modifier_words() -> None:
    assert "一级分类" in _compress("各个一级商品分类的商品金额")
    assert "商品" not in _compress("各个一级商品分类的商品金额")


def test_compressed_variant_kept_when_enough_chars_survive() -> None:
    pairs = dict(_compressed_variants([("一级商品分类", 1.0)]))
    assert pairs.get("一级分类") == 0.95


def test_compressed_variant_rejected_when_it_degenerates() -> None:
    """`商品金额`(4) → `金额`(2) 只剩一半字，必须拒绝，否则"金额"会命中一切。"""
    assert _compressed_variants([("商品金额", 1.0)]) == []


def test_question_with_inserted_word_still_hits_alias() -> None:
    """别名「一级分类」要能命中「一级商品分类」—— 这条就是 B07 认输的原因。"""
    b = _bundle(terms=_cat_terms())
    names = {h.name for h in recall("各个一级商品分类的商品金额", b, use_vector=False).hits}
    assert "categories.level" in names


def test_short_compressed_hits_are_dropped() -> None:
    """压缩文本里 2 字的碎片不能进：别名「金额」在压缩文本上命中也要被长度闸挡掉。"""
    terms = [
        {"id": 9, "name": "orders.goods_amount", "business_name": "商品金额",
         "table": "orders", "column": "goods_amount", "aliases": ["金额"],
         "biz_desc": "", "meta": {}},
    ]
    b = _bundle(terms=terms)
    # 原问题里没有"金额"，压缩后才出现，且长度 2 < 长度闸
    hits = recall("各一级商品分类的情况", b, use_vector=False).hits
    assert all(h.name != "orders.goods_amount" for h in hits)
    assert COMPRESS_MIN_SPAN > 2


# ---------------------------------------------------------------- 表级条目
def test_table_level_entry_is_searchable_by_business_name() -> None:
    b = _bundle(terms=_cat_terms())
    result = recall("一共涉及多少个商品分类", b, use_vector=False)
    assert "categories" in result.hit_tables


def test_table_level_entry_indexes_table_name() -> None:
    b = _bundle(terms=_cat_terms())
    assert "categories" in recall("categories 这张表怎么用", b, use_vector=False).hit_tables


# ---------------------------------------------------------------- 关联边
def _rel(idx: int, child: tuple, parent: tuple) -> dict:
    return {"id": idx, "name": f"{child[0]}.{child[1]}->{parent[0]}.{parent[1]}",
            "table": child[0], "column": child[1], "aliases": [],
            "meta": {"kind": "fk", "child": list(child), "parent": list(parent)}}


def test_relation_pulled_in_by_hit_table() -> None:
    rels = [_rel(11, ("order_items", "order_id"), ("orders", "order_id"))]
    b = _bundle(terms=_cat_terms(), relations=rels)
    hits = recall("各商品的行小计合计是多少", b, use_vector=False).hits
    assert any(h.entity_type == "relation" and h.source == "expand" for h in hits)


def test_table_only_hit_does_not_anchor_relations() -> None:
    """表级条目（无列）命中不拉边：否则每道含"商品"的题都会多出四五条无关 JOIN。"""
    rels = [_rel(11, ("order_items", "order_id"), ("orders", "order_id"))]
    b = _bundle(
        terms=[{"id": 1, "name": "order_items", "business_name": "订单明细",
                "table": "order_items", "column": None, "aliases": ["订单明细"],
                "biz_desc": "", "meta": {}}],
        relations=rels,
    )
    hits = recall("订单明细", b, use_vector=False).hits
    assert all(h.entity_type != "relation" for h in hits)


def test_each_table_contributes_at_most_two_edges() -> None:
    """`order_items` 一家有 5 条边，不能把名额占满 —— 否则 categories 的自关联进不来。"""
    rels = [
        _rel(11, ("order_items", "order_id"), ("orders", "order_id")),
        _rel(12, ("order_items", "product_id"), ("products", "product_id")),
        _rel(13, ("order_items", "category_id"), ("categories", "category_id")),
        _rel(14, ("order_items", "order_id"), ("payments", "order_id")),
        _rel(15, ("order_items", "customer_id"), ("customers", "customer_id")),
        _rel(16, ("categories", "parent_id"), ("categories", "category_id")),
    ]
    b = _bundle(terms=_cat_terms(), relations=rels)
    hits = [h for h in recall("各商品一级分类的行小计", b, use_vector=False).hits
            if h.entity_type == "relation" and h.item["table"] == "order_items"]
    assert len(hits) <= MAX_EDGES_PER_TABLE
    # 自关联边必须还在（它是"一级分类"唯一的解法）
    names = {h.name for h in recall("各商品一级分类的行小计", b, use_vector=False).hits}
    assert "categories.parent_id->categories.category_id" in names


# ---------------------------------------------------------------- 向量索引
def test_relations_are_not_indexed_for_vector_search() -> None:
    b = _bundle(terms=_cat_terms(),
                relations=[_rel(11, ("order_items", "order_id"), ("orders", "order_id"))])
    ids = [d["id"] for d in _documents(b)]
    assert not any(doc.startswith("relation:") for doc in ids)
