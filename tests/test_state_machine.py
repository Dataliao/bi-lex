"""状态机：6×6 全组合（S5 验收①）。

非法迁移必须抛异常。这条测试看似机械，实际守的是"审核不被绕过"：
只要有一条捷径能直通 active，冷启动 100% candidate 的约束就形同虚设。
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
    assert len(STATES) == 6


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


def test_cannot_jump_from_candidate_to_active() -> None:
    """冷启动条目必须经过 validating，不能一步到位。"""
    assert not can_transition("candidate", "active")


def test_rolled_back_must_return_to_candidate() -> None:
    assert can_transition("rolled_back", "candidate")
    assert not can_transition("rolled_back", "active")


def test_retrievable_includes_stale_but_never_candidate() -> None:
    """S9 明确禁止"过期即下架"：stale 要留在召回池里降权，而不是被摘掉。

    真正该被排除的是"还没审的"（candidate）与"已作废的"（deprecated）。
    """
    assert RETRIEVABLE == {"active", "validating", "stale"}
    assert "candidate" not in RETRIEVABLE
    assert "deprecated" not in RETRIEVABLE


def test_upsert_defaults_to_candidate() -> None:
    """默认值必须是 candidate：写错一次就是绕过审核一次，默认值是最容易失守的地方。"""
    default = inspect.signature(upsert_entity).parameters["status"].default
    assert default == "candidate"


def test_unknown_state_rejected() -> None:
    with pytest.raises(IllegalTransition):
        can_transition("active", "published")
