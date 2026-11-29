"""口径规则种子：给"多个近义列都说得通"的字段补上**选择规则**与**业务叫法**。

为什么这批知识必须手写、不能让模型生成：
口径来自业务库设计时钉死的约定（列注释与对账口径）。口径错一次不是错一道题，
是把同一类题全错 —— 而且答出来"看起来完全正常"，比认输危险得多。

为什么规则挂在列上而不是新建条目：
`usage_rule` 本来就是条目字段，渲染时进【筛选口径】区。挂新条目反而会多出一层
"规则指向哪一列"的间接引用 —— 一个字段能表达的事不必用两张表。

为什么规则放在 `data/rules/<业务库名>.json` 而不是写在本文件里：
口径是**跟着业务库走**的资产（电商库讲 orders 与 cart_items 之别，财务库讲借贷方向与
期间口径），写死在 .py 里换一次库就变成静默失效：一条都匹配不上，只留一行 warning，
系统照常回答，只是"多义列该用哪个"的知识全空。按库名分文件后，换库 = 加一个文件。
读 JSON 的做法与 `lexicon/alias_seed.py` 一致。
"""

from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import select

from config.settings import PROJECT_ROOT, settings
from db.models import Entry
from db.session import system_session
from lexicon.store import add_alias
from telemetry.logger import get_logger

log = get_logger(__name__)

RULES_DIR = PROJECT_ROOT / "data" / "rules"


def rules_path(database: str | None = None) -> Path:
    """当前业务库对应的口径文件。

    库名取配置（`business_db_name`），不写死 —— 换库换文件，代码不动。
    `RULES_FILE` 用于「口径文件不放在默认目录」的场景（多环境共用一份/审计目录）。
    """
    if settings.rules_file:
        return Path(settings.rules_file).expanduser().resolve()
    name = database or settings.business_db_name or ""
    return RULES_DIR / f"{name}.json"


def _load_rules(path: Path) -> list[dict]:
    if not path.exists():
        log.warning("口径种子不存在，跳过：{}（新库需要补一份同库名的 json）", path)
        return []
    payload = json.loads(path.read_text(encoding="utf-8"))
    rules = payload.get("rules") if isinstance(payload, dict) else payload
    if not isinstance(rules, list):
        raise ValueError(f'口径种子格式不对，应为 {{"rules": [...]}}：{path}')

    # 文件里声明的库名必须等于当前执行库。口径是「同一张图里多个列都说得通时选哪个」，
    # 跨库套用的结果不是报错，而是"每条都挂不上"或"挂到同名却不同义的列上"——
    # 两种都会让系统照常回答、只是全错，必须在这里拦死。
    declared = str((payload.get("database") if isinstance(payload, dict) else "") or "").strip()
    current = settings.business_db_name
    if declared and declared != current:
        raise ValueError(
            f"口径种子属于 `{declared}` 库，当前执行库是 `{current}`：拒绝加载（{path}）。"
            "换库请补一份同库名的规则文件，不要复用别的库的口径。"
        )
    return rules


def load_rule_seed(path: Path | None = None) -> int:
    """补别名 + 写口径规则。幂等：别名重复跳过，规则相同不重写。

    返回**实际写入口径规则的条目数**（别名数量不计，别名由 `align_alias_status` 统一放行）。
    """
    rules = _load_rules(path or rules_path())
    if not rules:
        return 0

    written = 0
    matched = 0
    missing: list[str] = []

    with system_session() as s:
        for rule in rules:
            name = str(rule.get("entry") or "")
            if not name:
                raise ValueError(f"口径种子有条目缺少 entry 字段：{rule!r}")

            entry = s.execute(select(Entry).filter_by(name=name)).scalars().first()
            if entry is None:
                # 冷启动还没跑到这一列就跳过，不抛错 —— 种子是可选增强，不是启动前置条件
                missing.append(name)
                continue

            matched += 1
            for alias in rule.get("aliases") or ():
                add_alias(s, entry.id, str(alias), alias_type="term")

            text = str(rule.get("usage_rule") or "")
            if text and entry.usage_rule != text:
                entry.usage_rule = text
                written += 1

    if missing:
        log.warning("口径种子有 {} 条找不到对应条目（先跑冷启动）：{}", len(missing), missing)

    # 一条都挂不上 = 种子文件和业务库不是同一套表。这种情况不能只留 warning：
    # 过期口径跑在新库上时系统照常回答，只是知识全空 —— 静默失效比报错难查得多。
    if not matched:
        log.error(
            "口径种子 {} 条全部未匹配业务库 {}，规则等于没灌：检查 {} 是否对应本库",
            len(rules),
            settings.business_db_name,
            path or rules_path(),
        )

    log.info("口径种子：写入规则 {} 条 / 命中条目 {} 条 / 缺条目 {} 条", written, matched, len(missing))
    return written
