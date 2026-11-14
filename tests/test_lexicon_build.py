"""词典构建编排（lexicon.build）。

用替身替换五个步骤，守的是**顺序**与**并发**——这两件事错了，
表现都是"接口返回成功、检索仍然为空"，最难查。
"""

from __future__ import annotations

import pytest

import lexicon.build as lb


class _Bundle:
    snapshot_id = 9
    entity_count = 12


def test_requires_schema_snapshot(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("profile.service.latest_schema_id", lambda: None)

    with pytest.raises(lb.BuildError) as excinfo:
        lb.build_lexicon()
    assert "画像" in str(excinfo.value)


def test_steps_run_in_order(monkeypatch: pytest.MonkeyPatch) -> None:
    """放行必须在快照之前，对齐也必须落在快照之前 —— 否则快照里没有 active 条目/别名。"""
    calls: list[str] = []

    monkeypatch.setattr("profile.service.latest_schema_id", lambda: 7)
    monkeypatch.setattr(lb, "bootstrap_from_profile", lambda sid: calls.append(f"bootstrap:{sid}"))
    monkeypatch.setattr(lb, "promote_all", lambda **kw: (calls.append("promote"), 5)[1])
    monkeypatch.setattr(lb, "load_alias_seed", lambda: (calls.append("alias_seed"), 3)[1])
    monkeypatch.setattr(lb, "align_alias_status", lambda: (calls.append("alias_align"), 2)[1])
    monkeypatch.setattr(lb, "build_snapshot", lambda **kw: (calls.append("snapshot"), _Bundle())[1])
    counts = iter([(10, 0), (14, 3)])
    monkeypatch.setattr(lb, "_row_counts", lambda: next(counts))

    report = lb.build_lexicon(promote=True)

    assert calls == ["bootstrap:7", "promote", "alias_seed", "alias_align", "snapshot"]
    assert report.schema_snapshot_id == 7
    assert report.snapshot_id == 9
    assert report.created == 4  # 14 - 10
    assert (report.promoted, report.aliases_added, report.alias_fixed) == (5, 3, 2)
    assert report.promote_requested is True


def test_no_promote_skips_promotion(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("profile.service.latest_schema_id", lambda: 7)
    monkeypatch.setattr(lb, "bootstrap_from_profile", lambda sid: None)
    monkeypatch.setattr(lb, "promote_all", lambda **kw: pytest.fail("不该放行"))
    monkeypatch.setattr(lb, "load_alias_seed", lambda: 0)
    monkeypatch.setattr(lb, "align_alias_status", lambda: 0)
    monkeypatch.setattr(lb, "build_snapshot", lambda **kw: _Bundle())
    monkeypatch.setattr(lb, "_row_counts", lambda: (10, 0))

    report = lb.build_lexicon(promote=False)

    assert report.promoted == 0
    assert report.promote_requested is False


def test_busy_when_lock_held(monkeypatch: pytest.MonkeyPatch) -> None:
    """页面连点两下：第二次必须立刻失败，不能并发跑状态迁移。"""
    monkeypatch.setattr("profile.service.latest_schema_id", lambda: 7)

    assert lb._lock.acquire(blocking=False)
    try:
        with pytest.raises(lb.BuildBusy):
            lb.build_lexicon()
    finally:
        lb._lock.release()

    # 释放后应能正常进入（这里只验证锁没被漏掉）
    monkeypatch.setattr(lb, "bootstrap_from_profile", lambda sid: None)
    monkeypatch.setattr(lb, "promote_all", lambda **kw: 0)
    monkeypatch.setattr(lb, "load_alias_seed", lambda: 0)
    monkeypatch.setattr(lb, "align_alias_status", lambda: 0)
    monkeypatch.setattr(lb, "build_snapshot", lambda **kw: _Bundle())
    monkeypatch.setattr(lb, "_row_counts", lambda: (0, 0))
    assert lb.build_lexicon().snapshot_id == 9


def test_report_serializable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("profile.service.latest_schema_id", lambda: 7)
    monkeypatch.setattr(lb, "bootstrap_from_profile", lambda sid: None)
    monkeypatch.setattr(lb, "promote_all", lambda **kw: 0)
    monkeypatch.setattr(lb, "load_alias_seed", lambda: 0)
    monkeypatch.setattr(lb, "align_alias_status", lambda: 0)
    monkeypatch.setattr(lb, "build_snapshot", lambda **kw: _Bundle())
    monkeypatch.setattr(lb, "_row_counts", lambda: (0, 0))

    payload = lb.build_lexicon().to_dict()
    assert set(payload) == {
        "schema_snapshot_id", "snapshot_id", "entity_count", "created",
        "promoted", "aliases_added", "alias_fixed", "duration_ms", "promote_requested",
    }
    assert payload["duration_ms"] >= 0
