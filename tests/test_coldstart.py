"""冷启动画像（profile.coldstart）。

守三条：
1. 一张快照都没有 → 必须采一次（否则第一句提问就死在 get_schema）；
2. 已有快照 → 必须不采（画像扫描是分钟级成本，不能每次重启都付）；
3. 采失败 → 必须带原因报错，不能留下"表有了但问不了"的半成品状态。
"""

from __future__ import annotations

import pytest

from config.settings import settings
from profile.coldstart import (
    ColdStartError,
    _latest_snapshot_id,
    _snapshot_counts,
    ensure_profile,
)


class _FakeResult:
    """替身：只保留 ensure_profile 会读的字段。"""

    def __init__(self, snapshot_id=7, tables=11, columns=127, reused=False, quality=0.8123):
        self.snapshot_id = snapshot_id
        self.reused = reused
        self.stats = {
            "tables": tables,
            "columns": columns,
            "relations": {"total": 24, "pass": 3, "fk": 3},
            "quality_score": quality,
        }


@pytest.fixture(autouse=True)
def _enabled(monkeypatch):
    monkeypatch.setattr(settings, "profile_auto_init", True)


def _boom():
    raise AssertionError("已有画像时不得重新采集")


def test_collects_when_no_snapshot() -> None:
    report = ensure_profile(run=lambda: _FakeResult(), latest=lambda: None)

    assert report.enabled and not report.skipped
    assert report.snapshot_id == 7
    assert (report.tables, report.columns) == (11, 127)
    assert (report.relations_total, report.relations_passed) == (24, 3)
    assert report.quality == pytest.approx(0.8123)


def test_skips_when_snapshot_exists() -> None:
    report = ensure_profile(run=_boom, latest=lambda: 5)

    assert report.skipped and report.enabled
    assert report.snapshot_id == 5


def test_force_recollects() -> None:
    report = ensure_profile(run=lambda: _FakeResult(snapshot_id=9), latest=lambda: 5, force=True)

    assert not report.skipped
    assert report.snapshot_id == 9


def test_disabled_by_setting(monkeypatch) -> None:
    monkeypatch.setattr(settings, "profile_auto_init", False)

    report = ensure_profile(run=_boom, latest=lambda: None)

    assert report.enabled is False
    assert report.skipped is True
    assert report.snapshot_id is None


def test_failure_raises_with_reason() -> None:
    def _broken():
        raise RuntimeError("Access denied for information_schema")

    with pytest.raises(ColdStartError) as excinfo:
        ensure_profile(run=_broken, latest=lambda: None)
    assert "Access denied" in str(excinfo.value)


def test_empty_business_db_does_not_explode() -> None:
    """业务库连上了但没表：不报错，报 0 并留 warning（多半是连错库）。"""
    report = ensure_profile(run=lambda: _FakeResult(tables=0, columns=0), latest=lambda: None)

    assert report.tables == 0
    assert report.skipped is False


def test_report_serializable() -> None:
    payload = ensure_profile(run=lambda: _FakeResult(), latest=lambda: None).to_dict()

    assert set(payload) == {
        "enabled", "skipped", "source", "snapshot_id",
        "tables", "columns", "relations_total", "relations_passed", "quality", "reused",
    }
    assert payload["source"]


def test_skip_reports_real_snapshot_size() -> None:
    """跳过分支必须报出真实规模。

    这里曾经因为类名写错（用了早已改名的 `SchemaSnapshot`）恒返回 (0, 0)，
    异常又被 `debug` 级别吞掉 —— 启动日志上"表=0 列=0"看起来完全正常，
    实际是"读不到"。测试只断言跳过与 id，于是这个假数字一路活到了线上日志里。
    """
    latest = _latest_snapshot_id()
    if not latest:
        pytest.skip("库里还没有画像快照")
    tables, columns = _snapshot_counts(latest)
    assert tables > 0
    assert columns > 0
