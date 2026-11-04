"""演化回路测试：判据三档、结果归一、overlay 合成、候选不直通。

三档判据必须**各有触发案例**（S8 验收②），这里用构造数据把三档都打出来；
overlay 用真实快照验证"空变更集 = 原样"（验收⑤）；
"候选永不直通 active"（验收④）用"未回放就签署必须报错"钉住。
"""

from __future__ import annotations

import pytest

from engine.evolution.overlay import Change, apply_overlay, same_content
from engine.evolution.verdict import (
    ACCEPT,
    NEEDS_REVIEW,
    REJECT,
    judge,
    mcnemar_exact,
    normalize_rows,
    same_result,
)
from lexicon.store import SnapshotBundle, current_snapshot_id, load_snapshot

# --------------------------------------------------------------------------
# 结果归一
# --------------------------------------------------------------------------
def test_normalize_is_order_insensitive() -> None:
    a = normalize_rows([["华东", 3], ["华南", 5]])
    b = normalize_rows([["华南", 5], ["华东", 3]])
    assert a == b


def test_normalize_rounds_floats_and_lowers_text() -> None:
    a = normalize_rows([[1234.56789, "ABC"]])
    b = normalize_rows([[1234.5679, "abc"]])
    assert a == b


def test_normalize_marks_null() -> None:
    assert normalize_rows([[None]]) == [("∅",)]


def test_same_result_ignores_column_names() -> None:
    got = (["c", "订单数"], [["已付款", 9]])
    want = (["order_status", "cnt"], [["已付款", 9]])
    assert same_result(got, want)


def test_same_result_detects_difference() -> None:
    got = (["c"], [["已付款", 9]])
    want = (["c"], [["已付款", 10]])
    assert not same_result(got, want)


# --------------------------------------------------------------------------
# 三档判据：每档一个真实触发案例
# --------------------------------------------------------------------------
def test_accept_when_no_regression_and_some_fix() -> None:
    v = judge({"A": True, "B": False, "C": True}, {"A": True, "B": True, "C": True})
    assert v.verdict == ACCEPT
    assert v.improved == ["B"] and v.regressed == []


def test_reject_when_only_regressions() -> None:
    v = judge({"A": True, "B": True}, {"A": False, "B": True})
    assert v.verdict == REJECT
    assert v.regressed == ["A"] and v.improved == []


def test_needs_review_when_mixed() -> None:
    """一题变对、一题退步：净收益 0，必须人看 —— 不能自动放行。"""
    v = judge({"A": True, "B": False}, {"A": False, "B": True})
    assert v.verdict == NEEDS_REVIEW
    assert v.improved and v.regressed


def test_needs_review_when_nothing_changes() -> None:
    v = judge({"A": True}, {"A": True})
    assert v.verdict == NEEDS_REVIEW


def test_no_overlap_needs_review() -> None:
    v = judge({"A": True}, {"B": True})
    assert v.verdict == NEEDS_REVIEW and "重叠" in v.note


def test_mcnemar_exact_basics() -> None:
    assert mcnemar_exact(0, 0) == 1.0
    assert mcnemar_exact(0, 5) == pytest.approx(0.0625, abs=1e-4)
    assert mcnemar_exact(2, 2) == 1.0


# --------------------------------------------------------------------------
# overlay
# --------------------------------------------------------------------------
def _bundle() -> SnapshotBundle:
    return SnapshotBundle(
        snapshot_id=42, entity_count=2, alias_count=1, content_hash="base",
        terms=[
            {"id": 1, "name": "orders.order_status", "business_name": "订单状态",
             "table": "orders", "column": "order_status", "aliases": ["order_status"],
             "biz_desc": "订单状态", "usage_rule": None, "meta": {}},
        ],
        values=[
            {"id": 2, "name": "addresses.region=华东", "business_name": None,
             "table": "addresses", "column": "region", "aliases": ["华东"],
             "biz_desc": "", "usage_rule": None, "meta": {"value": "华东"}},
        ],
    )


def test_empty_overlay_is_identical() -> None:
    base = _bundle()
    assert same_content(base, apply_overlay(base, []))


def test_add_alias_shows_up() -> None:
    base = _bundle()
    out = apply_overlay(base, [
        Change(op="add_alias", entity_type="value", name="addresses.region=华东", alias="江浙沪")
    ])
    item = next(i for i in out.values if i["name"] == "addresses.region=华东")
    assert "江浙沪" in item["aliases"]
    assert "江浙沪" not in base.values[0]["aliases"], "overlay 不能改基线（deepcopy）"


def test_add_alias_on_missing_entity_is_ignored() -> None:
    """实体不在基线里 → 丢弃。宁可少一条，也不凭空造实体。"""
    out = apply_overlay(_bundle(), [
        Change(op="add_alias", entity_type="value", name="nope.x=y", alias="a")
    ])
    assert out.entity_count == 2


def test_update_desc_and_deprecate() -> None:
    base = _bundle()
    out = apply_overlay(base, [
        Change(op="update_desc", entity_type="term", name="orders.order_status",
               payload={"biz_desc": "订单状态：待付款/已付款"}),
        Change(op="deprecate", entity_type="value", name="addresses.region=华东"),
    ])
    term = next(i for i in out.terms if i["name"] == "orders.order_status")
    assert term["biz_desc"] == "订单状态：待付款/已付款"
    assert not out.values


def test_unknown_op_is_ignored_not_crashed() -> None:
    out = apply_overlay(_bundle(), [Change(op="explode", entity_type="term", name="x")])
    assert out.entity_count == 2


def test_fingerprint_is_stable_regardless_of_change_order() -> None:
    base = _bundle()
    a = apply_overlay(base, [
        Change(op="add_alias", entity_type="value", name="addresses.region=华东", alias="江浙沪"),
        Change(op="add_alias", entity_type="value", name="addresses.region=华东", alias="包邮区"),
    ])
    b = apply_overlay(base, [
        Change(op="add_alias", entity_type="value", name="addresses.region=华东", alias="包邮区"),
        Change(op="add_alias", entity_type="value", name="addresses.region=华东", alias="江浙沪"),
    ])
    assert a.content_hash == b.content_hash, "回放可复现（验收①）靠的是这个指纹稳定"


# --------------------------------------------------------------------------
# 候选不直通 active（验收④）
# --------------------------------------------------------------------------
pytestmark_db = pytest.mark.skipif(current_snapshot_id() is None, reason="没有快照")


@pytestmark_db
def test_sign_refused_without_replay_verdict() -> None:
    from engine.evolution.changeset import ChangesetError, create, sign

    cs_id = create("测试：未回放就签", [
        Change(op="add_alias", entity_type="value", name="addresses.region=华东", alias="测试别名")
    ])
    with pytest.raises(ChangesetError, match="不能签署"):
        sign(cs_id, operator="test")


@pytestmark_db
def test_affected_subset_follows_changed_columns() -> None:
    from engine.evolution.changeset import affected_subset

    qids = {g.qid for g in affected_subset([
        Change(op="add_alias", entity_type="value", name="addresses.region=华东", alias="江浙沪")
    ], limit=50)}
    assert qids, "addresses/region 应该能反查出题目"
    assert all(q.startswith(("A", "B", "C", "D", "E")) for q in qids)


@pytestmark_db
def test_empty_changeset_equivalence_through_recall() -> None:
    """overlay(base, []) 的召回必须与 base 逐项一致（验收⑤）。"""
    from engine.recall import recall

    base = load_snapshot()
    overlay = apply_overlay(base, [])
    for question in ("各订单状态下的商品购买件数", "每个会员等级在各区域有多少客户", "江浙沪地区订单金额"):
        a = recall(question, base, use_vector=False)
        b = recall(question, overlay, use_vector=False)
        assert [(h.name, round(h.score, 3)) for h in a.hits] == [
            (h.name, round(h.score, 3)) for h in b.hits
        ], question
