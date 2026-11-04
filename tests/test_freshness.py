"""时效判定测试：纯函数，不连库。

只有一条规则值得反复钉：**缺信息不判过期**。没有核验时间就不动它 ——
误杀一条正确知识，比留着一条过期知识贵得多。
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

from config.settings import settings
from lexicon.freshness import assess, factor, needs_stale, next_verify_due, normalize_ts, parse_day

TODAY = date(2026, 11, 4)


def _item(days_ago: int | None, valid_to: str | None = None, status: str = "active") -> dict:
    return {
        "name": "x.y",
        "status": status,
        "verified_at": (TODAY - timedelta(days=days_ago)).isoformat() if days_ago is not None else None,
        "valid_to": valid_to,
    }


def test_fresh_item_has_full_weight() -> None:
    got = assess(_item(3), TODAY)
    assert got.tier == "fresh" and got.factor == 1.0


def test_warn_tier_decays() -> None:
    got = assess(_item(settings.freshness_warn_days + 1), TODAY)
    assert got.tier == "warn" and got.factor == settings.freshness_decay_warn


def test_stale_tier_decays_further() -> None:
    got = assess(_item(settings.freshness_stale_days + 1), TODAY)
    assert got.tier == "stale" and got.factor == settings.freshness_decay_stale


def test_expired_valid_to_takes_lowest_weight_but_still_counted() -> None:
    got = assess(_item(1, valid_to=(TODAY - timedelta(days=1)).isoformat()), TODAY)
    assert got.tier == "expired" and got.factor == settings.freshness_decay_stale


def test_missing_verified_at_is_unknown_not_stale() -> None:
    got = assess(_item(None), TODAY)
    assert got.tier == "unknown" and got.factor == 1.0


def test_factor_matches_assess() -> None:
    item = _item(settings.freshness_stale_days + 5)
    assert factor(item, TODAY) == assess(item, TODAY).factor


def test_needs_stale_only_for_active() -> None:
    old = _item(settings.freshness_stale_days + 1)
    assert needs_stale("active", old, TODAY)
    assert not needs_stale("stale", old, TODAY), "已经是 stale 的不该反复打标"
    assert not needs_stale("candidate", old, TODAY)


def test_needs_stale_false_without_verified_at() -> None:
    assert not needs_stale("active", _item(None), TODAY), "缺信息不是过期证据"


def test_needs_stale_true_when_valid_to_passed() -> None:
    item = _item(1, valid_to=(TODAY - timedelta(days=1)).isoformat())
    assert needs_stale("active", item, TODAY)


def test_needs_stale_accepts_orm_like_object() -> None:
    class Row:
        valid_to = None
        last_verified_at = datetime.combine(
            TODAY - timedelta(days=settings.freshness_stale_days + 1), datetime.min.time()
        )

    assert needs_stale("active", Row(), TODAY)


def test_parse_day_formats() -> None:
    assert parse_day("2026-11-04") == TODAY
    assert parse_day("2026-11-04T13:20:00") == TODAY
    assert parse_day(datetime(2026, 11, 4, 1, 2)) == TODAY
    assert parse_day(None) is None
    assert parse_day("不是日期") is None


def test_next_verify_due() -> None:
    due = next_verify_due(datetime(2026, 11, 4, 0, 0))
    assert due == TODAY + timedelta(days=settings.freshness_warn_days)
    assert next_verify_due(None) is None


def test_normalize_ts_is_date_only() -> None:
    assert normalize_ts(datetime(2026, 11, 4, 15, 30)) == "2026-11-04"
    assert normalize_ts(None) is None
