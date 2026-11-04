"""关系三闸：不连库，纯判定。

这三条闸的价值全在"拒"上 —— 放过一条假边，模型就会写出跑得通但语义错的 JOIN。
"""

from __future__ import annotations

from profile.relations import judge, summarize, to_graph


def _judge(child: set[str], parent: set[str], parent_rows: int):
    return judge(
        child_values=child, parent_values=parent, parent_rows=parent_rows,
        c_table="order_items", c_col="category_id",
        p_table="categories", p_col="category_id",
    )


def test_pass_when_full_containment_and_unique_parent() -> None:
    e = _judge({"1", "2", "3"}, {"1", "2", "3", "4"}, parent_rows=4)
    assert e.gate_result == "pass"
    assert e.inclusion_rate == 1.0
    assert e.uniqueness_rate == 1.0
    assert e.confidence == 0.8
    assert e.orphan_count == 0


def test_reject_on_any_orphan() -> None:
    """孤儿值 >0 一律拒。不做"包含度 99% 也还行"的宽容 —— 那 1% 正是脏数据。"""
    e = _judge({"1", "2", "999"}, {"1", "2"}, parent_rows=2)
    assert e.gate_result == "rejected"
    assert e.orphan_count == 1
    assert "孤儿值 1 个" in e.reason


def test_reject_when_parent_not_unique() -> None:
    e = _judge({"1"}, {"1", "2"}, parent_rows=4)
    assert e.gate_result == "rejected"
    assert "父列不唯一" in e.reason


def test_reject_when_child_empty() -> None:
    e = _judge(set(), {"1", "2"}, parent_rows=2)
    assert e.gate_result == "rejected"
    assert "distinct=0" in e.reason


def test_graph_only_keeps_passing_edges() -> None:
    ok = _judge({"1"}, {"1"}, parent_rows=1)
    bad = _judge({"1", "9"}, {"1"}, parent_rows=1)
    graph = to_graph([ok, bad])
    assert len(graph["order_items"]) == 1
    assert summarize([ok, bad]) == {"pass": 1, "rejected": 1, "total": 2, "fk": 0}


def test_confidence_uses_inclusion_and_uniqueness() -> None:
    e = _judge({"1", "2"}, {"1", "2"}, parent_rows=2)
    assert e.confidence == 0.8
