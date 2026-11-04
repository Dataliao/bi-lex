"""确定性路径测试：命中就复用、差一个字就重新生成、时间占位符要替换。

这条路径的风险不是"没命中"，而是**误命中** ——
拿一条形似问题的 SQL 去回答另一句话，结果看起来完全正常，但答的不是问的那件事。
所以判据只有"归一化后完全相等"，没有任何模糊匹配。
"""

from __future__ import annotations

from datetime import date

from engine import deterministic
from engine.normalize import question_hash
from engine.normalize import extract_time_range
from lexicon.store import SnapshotBundle


def _bundle(metrics: list[dict], snapshot_id: int = 7, content_hash: str = "h7") -> SnapshotBundle:
    return SnapshotBundle(
        snapshot_id=snapshot_id, entity_count=len(metrics), alias_count=0,
        content_hash=content_hash, metrics=metrics,
    )


def _metric(question: str, sql: str, entity_id: int = 100) -> dict:
    return {
        "id": entity_id, "name": "metric:各状态订单数", "business_name": "各状态订单数",
        "table": "orders", "column": None, "aliases": [], "biz_desc": "", "usage_rule": None,
        "meta": {"sql_template": sql, "question_hash": question_hash(question),
                 "question_pattern": question},
    }


def setup_function() -> None:
    deterministic.clear_cache()


def test_hit_returns_sql() -> None:
    sql = "select order_status, count(*) as c from orders group by order_status"
    hit = deterministic.lookup("各订单状态有多少订单？", _bundle([_metric("各订单状态有多少订单？", sql)]))
    assert hit is not None and hit.sql == sql


def test_hit_ignores_punctuation_and_fullwidth() -> None:
    sql = "select order_status, count(*) as c from orders group by order_status"
    bundle = _bundle([_metric("各订单状态有多少订单", sql)])
    assert deterministic.lookup("各订单状态有多少订单？", bundle) is not None
    assert deterministic.lookup("  各订单状态有多少订单 ", bundle) is not None


def test_miss_on_different_question() -> None:
    """差一个字必须 miss。误命中比 miss 危险得多。"""
    sql = "select order_status, count(*) as c from orders group by order_status"
    bundle = _bundle([_metric("各订单状态有多少订单？", sql)])
    assert deterministic.lookup("各渠道有多少订单？", bundle) is None


def test_miss_when_bundle_has_no_metrics() -> None:
    assert deterministic.lookup("随便问", _bundle([])) is None
    assert deterministic.lookup("随便问", None) is None


def test_hit_by_pattern_when_hash_absent() -> None:
    """录入的人不该被迫先算哈希：只给原句也能命中。"""
    item = _metric("各状态订单数", "select 1")
    item["meta"].pop("question_hash")
    hit = deterministic.lookup("各状态订单数", _bundle([item]))
    assert hit is not None


def test_time_placeholders_are_substituted() -> None:
    tr = extract_time_range("上月订单数", date(2026, 11, 4))
    sql = (
        "select count(*) as c from orders "
        "where order_time >= '{{start}}' and order_time < '{{end}}'"
    )
    hit = deterministic.lookup("上月订单数", _bundle([_metric("上月订单数", sql)]), time_range=tr)
    assert hit is not None
    assert "2026-10-01" in hit.sql and "2026-11-01" in hit.sql


def test_unfilled_placeholder_aborts_reuse() -> None:
    """占位符没数据可填 → 宁可重新生成，也不把 `{{start}}` 送进数据库。"""
    sql = "select count(*) from orders where order_time >= '{{start}}'"
    hit = deterministic.lookup("上月订单数", _bundle([_metric("上月订单数", sql)]), time_range=None)
    assert hit is None


def test_index_follows_snapshot() -> None:
    """两个快照各有自己的 metric，同一进程内不能串味。"""
    a = _bundle([_metric("各状态订单数", "select 'a'", entity_id=1)], snapshot_id=1, content_hash="ha")
    b = _bundle([_metric("各渠道订单数", "select 'b'", entity_id=2)], snapshot_id=2, content_hash="hb")
    assert deterministic.lookup("各状态订单数", a).sql == "select 'a'"
    assert deterministic.lookup("各状态订单数", b) is None
    assert deterministic.lookup("各渠道订单数", b).sql == "select 'b'"
