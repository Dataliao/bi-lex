"""修复测试：五类错误的分派、重试上限、白名单换值。

换值这块最需要钉死的是**边界**：什么情况下必须"不换"。
换错比不换更糟 —— 用户看到的是一份看起来正常、实际口径错的结果。
"""

from __future__ import annotations

import pytest

from config.settings import settings
from engine.context import DictionaryContext
from engine.execute import ExecResult
from engine.repair import (
    classify_action,
    decide,
    swap_values,
    value_whitelist,
)
from lexicon.store import SnapshotBundle

SCHEMA = {
    "tables": [
        {"name": "addresses", "columns": [{"name": "region"}, {"name": "customer_id"}]},
        {"name": "orders", "columns": [{"name": "order_status"}, {"name": "customer_id"}]},
        {"name": "customers", "columns": [{"name": "member_level_name"}]},
    ]
}


def _bundle() -> SnapshotBundle:
    return SnapshotBundle(
        snapshot_id=1, entity_count=3, alias_count=2, content_hash="fake",
        values=[
            {"id": 1, "name": "addresses.region=华东", "table": "addresses", "column": "region",
             "aliases": ["华东", "江浙沪"], "meta": {"value": "华东"}},
            {"id": 2, "name": "addresses.region=华南", "table": "addresses", "column": "region",
             "aliases": ["华南"], "meta": {"value": "华南"}},
            {"id": 3, "name": "customers.member_level_name=铂金会员",
             "table": "customers", "column": "member_level_name",
             "aliases": ["铂金会员", "黑卡会员"], "meta": {"value": "铂金会员"}},
        ],
    )


def _ctx(candidates: list[dict] | None = None) -> DictionaryContext:
    return DictionaryContext(snapshot_id=1, candidates=candidates or [])


# --------------------------------------------------------------------------
# 分派
# --------------------------------------------------------------------------
@pytest.mark.parametrize(
    "error_type,expected",
    [
        ("syntax_error", "retry"),
        ("unknown_column", "retry"),
        ("unknown_table", "retry"),
        ("ambiguous_column", "retry"),
        ("group_by_error", "retry"),
        ("empty_result", "value_swap"),
        ("timeout", "degrade"),
        ("permission", "degrade"),
        ("other", "degrade"),
        (None, "none"),
    ],
)
def test_classify_action(error_type: str | None, expected: str) -> None:
    assert classify_action(error_type) == expected


def test_success_needs_no_repair() -> None:
    d = decide("q", "select 1", ExecResult(ok=True), 0, ctx=_ctx())
    assert d.action == "none" and not d.should_retry


def test_retry_carries_error_text() -> None:
    r = ExecResult(ok=False, error_type="unknown_column", error_message="1054 Unknown column 'x'")
    d = decide("q", "select x", r, 0, ctx=_ctx())
    assert d.should_retry and d.action == "retry"
    assert any("Unknown column" in line for line in d.feedback)


def test_retry_stops_at_limit() -> None:
    r = ExecResult(ok=False, error_type="syntax_error", error_message="1064")
    d = decide("q", "select", r, settings.max_repair_attempts, ctx=_ctx())
    assert not d.should_retry and d.action == "degrade"


def test_timeout_never_retries() -> None:
    r = ExecResult(ok=False, error_type="timeout", error_message="timeout")
    d = decide("q", "select", r, 0, ctx=_ctx())
    assert not d.should_retry and d.action == "degrade"


def test_empty_result_without_candidates_is_not_repaired() -> None:
    r = ExecResult(ok=True, error_type="empty_result")
    d = decide("q", "select 1", r, 0, ctx=_ctx())
    assert d.action == "none"


def test_empty_result_with_candidates_goes_to_swap() -> None:
    r = ExecResult(ok=True, error_type="empty_result")
    d = decide("q", "select 1", r, 0, ctx=_ctx([{"table": "addresses", "column": "region",
                                               "value": "华东", "similarity": 0.6}]))
    assert d.action == "value_swap"


# --------------------------------------------------------------------------
# 白名单
# --------------------------------------------------------------------------
def test_whitelist_maps_alias_to_canonical() -> None:
    wl = value_whitelist(_bundle())
    assert wl[("addresses", "region")] == {
        "华东": "华东", "江浙沪": "华东", "华南": "华南",
    }


def test_swap_alias_to_canonical() -> None:
    r = swap_values(
        "select count(*) as c from addresses a where a.region = '江浙沪'",
        bundle=_bundle(), ctx=_ctx(), schema=SCHEMA,
    )
    assert r.changed
    assert "'华东'" in r.sql and "江浙沪" not in r.sql
    assert r.changes[0].table == "addresses"


def test_swap_keeps_canonical_value_untouched() -> None:
    r = swap_values(
        "select count(*) as c from addresses a where a.region = '华东'",
        bundle=_bundle(), ctx=_ctx(), schema=SCHEMA,
    )
    assert not r.changed


def test_swap_never_invents_value_outside_whitelist() -> None:
    """库里没有的说法、又没有候选 → **不换**。这一条是 D7 的核心。"""
    r = swap_values(
        "select count(*) as c from customers c where c.member_level_name = '黑钻会员'",
        bundle=_bundle(), ctx=_ctx(), schema=SCHEMA,
    )
    assert not r.changed
    assert "黑钻会员" in r.sql


def test_swap_uses_candidate_when_value_not_even_an_alias() -> None:
    ctx = _ctx([{"table": "customers", "column": "member_level_name",
                 "value": "铂金会员", "similarity": 0.67}])
    r = swap_values(
        "select count(*) as c from customers c where c.member_level_name = '黑金会员'",
        bundle=_bundle(), ctx=ctx, schema=SCHEMA,
    )
    assert r.changed and "'铂金会员'" in r.sql


def test_swap_ignores_low_similarity_candidate() -> None:
    ctx = _ctx([{"table": "customers", "column": "member_level_name",
                 "value": "铂金会员", "similarity": 0.2}])
    r = swap_values(
        "select count(*) as c from customers c where c.member_level_name = '宇宙会员'",
        bundle=_bundle(), ctx=ctx, schema=SCHEMA,
    )
    assert not r.changed


def test_swap_resolves_unqualified_column_by_unique_owner() -> None:
    """`where region = '江浙沪'` 没写表名，也要能换 —— 但只在全库唯一时才补表名。"""
    r = swap_values(
        "select count(*) as c from addresses where region = '江浙沪'",
        bundle=_bundle(), ctx=_ctx(), schema=SCHEMA,
    )
    assert r.changed and "'华东'" in r.sql


def test_swap_does_nothing_for_ambiguous_column() -> None:
    """`customer_id` 同时属于 addresses 和 orders → 不猜表，也就不换。"""
    r = swap_values(
        "select count(*) as c from addresses where customer_id = '华东'",
        bundle=_bundle(), ctx=_ctx(), schema=SCHEMA,
    )
    assert not r.changed


def test_swap_leaves_non_string_literals_alone() -> None:
    r = swap_values(
        "select count(*) as c from addresses a where a.region = '华东' and a.customer_id > 3",
        bundle=_bundle(), ctx=_ctx(), schema=SCHEMA,
    )
    assert not r.changed


def test_swap_dedupes_in_list() -> None:
    r = swap_values(
        "select count(*) as c from addresses a where a.region in ('江浙沪','华东','华南')",
        bundle=_bundle(), ctx=_ctx(), schema=SCHEMA,
    )
    assert r.sql.count("'华东'") == 1


def test_swap_returns_original_on_unparsable_sql() -> None:
    sql = "select from where"
    r = swap_values(sql, bundle=_bundle(), ctx=_ctx(), schema=SCHEMA)
    assert r.sql == sql and not r.changed
