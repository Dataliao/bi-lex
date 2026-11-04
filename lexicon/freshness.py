"""时效：把"多久没核过"折算成召回权重。

S9 的禁止项写得很明确：**过期即下架会误伤仍然正确的知识**。所以这里只做两件事：
1. 算一个 `factor`（1.0 / 0.85 / 0.6），乘到召回分数上 —— 排序往后，但**还在池子里**；
2. 超过硬阈值才把状态标 `stale`，而 `stale` 同样留在 `RETRIEVABLE` 里，只是再降一档。

为什么把 `verified_at` / `valid_to` 物化进快照 item，而不是每次召回查库：
召回是每问一次跑一次的热路径，一次查询多打两次库不值当；而时间戳本身是知识的一部分
（"这条结论是哪天核的"），写进快照才自洽。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from config.settings import settings
from telemetry.logger import get_logger

log = get_logger(__name__)


def parse_day(value: Any) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(text[:19] if "T" in text else text[:19], fmt).date()
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(text).date()
    except ValueError:
        return None


@dataclass(frozen=True)
class Freshness:
    age_days: int | None
    factor: float
    tier: str  # fresh | warn | stale | expired | unknown

    def to_dict(self) -> dict[str, Any]:
        return {"age_days": self.age_days, "factor": self.factor, "tier": self.tier}


def assess(item: dict[str, Any], today: date | None = None) -> Freshness:
    """按条目自带的 `verified_at` / `valid_to` 判定。判断只依赖 item 本身，纯函数。"""
    today = today or date.today()
    valid_to = parse_day(item.get("valid_to"))
    if valid_to is not None and valid_to < today:
        # 有效期已过：仍然给分，但按最重一档降权（不摘出召回池）
        base = parse_day(item.get("verified_at"))
        age = (today - base).days if base else None
        return Freshness(age, settings.freshness_decay_stale, "expired")

    verified = parse_day(item.get("verified_at"))
    if verified is None:
        return Freshness(None, 1.0, "unknown")

    age = (today - verified).days
    if age >= settings.freshness_stale_days:
        return Freshness(age, settings.freshness_decay_stale, "stale")
    if age >= settings.freshness_warn_days:
        return Freshness(age, settings.freshness_decay_warn, "warn")
    return Freshness(age, 1.0, "fresh")


def factor(item: dict[str, Any], today: date | None = None) -> float:
    return assess(item, today).factor


def needs_stale(status: str, source: Any, today: date | None = None) -> bool:
    """是否该把 active 标成 stale。只看"多久没核"，不看用得多不多。

    `source` 可以是 ORM 实体，也可以是快照里的 dict —— 两种形态都要能判，
    否则"巡检看的是一套、召回看的另一套"这种漂移迟早出现。
    """
    if status != "active":
        return False
    today = today or date.today()

    def _pick(obj: Any, *keys: str) -> Any:
        for key in keys:
            value = obj.get(key) if isinstance(obj, dict) else getattr(obj, key, None)
            if value is not None:
                return value
        return None

    valid_to = parse_day(_pick(source, "valid_to"))
    if valid_to is not None and valid_to < today:
        return True

    verified_day = parse_day(_pick(source, "last_verified_at", "verified_at"))
    if verified_day is None:
        return False  # 没有核验时间就不动它 —— 缺信息不是"过期"的证据
    return (today - verified_day).days >= settings.freshness_stale_days


def next_verify_due(last_verified_at: datetime | None, today: date | None = None) -> date | None:
    """下次该核验的日期，用于巡检报表与界面提示。"""
    if last_verified_at is None:
        return None
    today = today or date.today()
    base = last_verified_at.date() if isinstance(last_verified_at, datetime) else last_verified_at
    return base + timedelta(days=settings.freshness_warn_days)


def normalize_ts(value: datetime | None) -> str | None:
    """写进快照的时间戳统一成 ISO 日期，避免时区/格式差异让快照 hash 天天变。"""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    return value.isoformat() if isinstance(value, date) else str(value)[:10]
