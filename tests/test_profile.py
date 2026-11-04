"""画像验收：数字要与 `verify_business.sql` 一致，幂等要真的幂等。

这里连的是真实 business_v2 —— 画像的线上化程度很高，"用假数据测通"并不能说明问题。
库不存在时整体跳过，不伪装成通过。
"""

from __future__ import annotations

import pytest

from db.session import ping_both
from profile.collector import run_profile
from profile.source import check_source

pytestmark = pytest.mark.skipif(
    ping_both().get("business") != "ok", reason="业务库不可达"
)


@pytest.fixture(scope="module")
def first_run():
    return run_profile()


def test_counts_match_baseline(first_run) -> None:
    assert first_run.table_count == 11
    assert first_run.column_count == 127
    assert first_run.stats["relations"]["fk"] == 16, "显式外键必须与库内一致（16 条）"


def test_idempotent_content_hash(first_run) -> None:
    """同一个库连跑两次，第二次必须复用快照且哈希相同。

    没有这条，S8 的回放就无法区分"内容变了"和"我又跑了一次"。
    """
    again = run_profile()
    assert again.reused is True
    assert again.stats["content_hash"] == first_run.stats["content_hash"]
    assert again.snapshot_id == first_run.snapshot_id


def test_semantic_type_filled_for_all_columns(first_run) -> None:
    columns = [c for t in first_run.tables for c in t.columns]
    assert columns
    assert all(c.semantic_type for c in columns), "语义类型不允许为空"
    assert all("confidence" in c.features for c in columns)


def test_semantic_gap_edges_are_inferred(first_run) -> None:
    """旧系统缺的两条边，必须由命名+取值推断补上，否则三表以上查询必然漏表。"""
    targets = {
        ("order_items", "category_id", "categories"),
        ("payments", "customer_id", "customers"),
    }
    passed = {
        (e.child_table, e.child_column, e.parent_table)
        for e in first_run.relations
        if e.gate_result == "pass"
    }
    assert targets <= passed, f"缺失：{targets - passed}"


def test_no_rejected_edge_is_passed_through(first_run) -> None:
    """被拒的边绝不能出现在渲染用的图里。"""
    from profile.relations import to_graph

    graph = to_graph(first_run.relations)
    rejected = [
        (e.child_table, e.child_column) for e in first_run.relations if e.gate_result != "pass"
    ]
    for table, column in rejected:
        assert column not in {edge["column"] for edge in graph.get(table, [])}


def test_source_check_reports_readonly_flag() -> None:
    check = check_source()
    assert check.reachable
    assert check.identity.startswith("mysql:")
    assert isinstance(check.readonly, bool)


def test_quality_score_high_on_curated_dataset(first_run) -> None:
    assert first_run.stats["quality_score"] >= 0.9
