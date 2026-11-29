"""状态机：4×4 全组合。

非法迁移必须抛异常。这条测试看似机械，实际守的是"审核不被绕过"：
只要有一条捷径能直通 active 又绕过候选，冷启动"一律 candidate"的约束就形同虚设。

（六态已砍到四态：`validating` 随回放下线，`rolled_back` 随变更集下线，
作废即 `deprecated`，误删可 `deprecated → active` 恢复。）
"""

from __future__ import annotations

import inspect

import pytest

from lexicon.state import (
    RETRIEVABLE,
    STATES,
    TRANSITIONS,
    IllegalTransition,
    can_transition,
    ensure_transition,
)
from lexicon.store import upsert_entity


def test_all_states_covered() -> None:
    assert set(TRANSITIONS) == set(STATES)
    assert len(STATES) == 4


@pytest.mark.parametrize("src", STATES)
@pytest.mark.parametrize("dst", STATES)
def test_transition_matrix(src: str, dst: str) -> None:
    allowed = dst in TRANSITIONS[src]
    if src == dst:
        with pytest.raises(IllegalTransition):
            ensure_transition(src, dst)
        return
    if allowed:
        ensure_transition(src, dst)  # 不抛即通过
    else:
        with pytest.raises(IllegalTransition):
            ensure_transition(src, dst)


def test_candidate_can_promote_in_one_step() -> None:
    """四态下 candidate → active 是合法的一步（放行由人触发，不需要中间态）。"""
    assert can_transition("candidate", "active")


def test_candidate_cannot_skip_to_stale() -> None:
    assert not can_transition("candidate", "stale"), "未审的条目不允许直接过期，必须先上线"


def test_deprecated_can_be_revived() -> None:
    assert can_transition("deprecated", "active")


def test_retrievable_includes_stale_but_never_candidate() -> None:
    """S9 明确禁止"过期即下架"：stale 要留在召回池里降权，而不是被摘掉。

    真正该被排除的是"还没审的"（candidate）与"已作废的"（deprecated）。
    """
    assert RETRIEVABLE == {"active", "stale"}
    assert "candidate" not in RETRIEVABLE
    assert "deprecated" not in RETRIEVABLE


def test_upsert_defaults_to_candidate() -> None:
    """默认值必须是 candidate：写错一次就是绕过审核一次，默认值是最容易失守的地方。"""
    default = inspect.signature(upsert_entity).parameters["status"].default
    assert default == "candidate"


def test_unknown_state_rejected() -> None:
    with pytest.raises(IllegalTransition):
        can_transition("active", "published")
