"""别名种子与别名状态对齐。

这两件事必须成对出现，原因是一个**已经踩过**的坑：
`load_alias_seed` 过去是直接 `session.add(LexAlias(...))`，没写 `status` ——
列默认值是 `candidate`，而 `load_snapshot` 只收 `RETRIEVABLE`（active/validating/stale）。
结果是别名在库里查得到、在检索里看不见，表现为"明明灌了别名却召回不到"。

所以本模块把"灌种子"和"对齐状态"放在一起，谁调用都绕不开第二步。
`tools/` 下的两个脚本保留薄封装（CLI 要 print），逻辑只此一份。
"""

from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import select

from db.models import LexAlias, LexAudit, LexEntity
from db.session import system_session
from lexicon.state import RETRIEVABLE
from telemetry.logger import get_logger

log = get_logger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SEED = PROJECT_ROOT / "legacy" / "evidence" / "questions" / "gold_set" / "alias_seed.json"


def load_alias_seed(path: Path | None = None) -> int:
    """把别名种子灌进 `lex_alias`，返回新增条数。

    别名不是猜出来的，是**用户说法**（江浙沪 → 华东、已妥投 → 已完成）。
    进词典后由 AC 精确命中，比模糊匹配可靠得多。
    幂等：同一 (entity, alias, type) 已存在就跳过。
    种子文件缺失返回 0 —— 调用方（启动/接口）不该因为缺一个可选种子就失败。
    """
    path = path or SEED
    if not path.exists():
        log.warning("别名种子不存在，跳过：{}", path)
        return 0

    seed = json.loads(path.read_text(encoding="utf-8"))
    added = 0
    missing = 0

    with system_session() as s:
        for alias, payload in seed.items():
            canonical = payload.get("canonical")
            if not canonical:
                continue
            entity = (
                s.query(LexEntity)
                .filter(LexEntity.entity_type == "value")
                .filter(LexEntity.name.endswith(f"={canonical}"))
                .first()
            )
            if entity is None:
                missing += 1
                continue
            exists = (
                s.query(LexAlias)
                .filter_by(entity_id=entity.id, alias=alias, alias_type="value")
                .one_or_none()
            )
            if exists is None:
                s.add(
                    LexAlias(
                        entity_id=entity.id,
                        alias=alias,
                        alias_type="value",
                        weight=1.0,
                        source="seed",
                    )
                )
                added += 1

    if missing:
        log.info("别名种子：{} 条在词典里找不到对应取值，跳过（画像可能没覆盖该列）", missing)
    log.info("别名种子：新增 {} 条（{}）", added, path.name)
    return added


def align_alias_status() -> int:
    """别名状态跟随所属实体：实体可检索 → 别名 active，否则 deprecated。

    返回修正条数。幂等：重复跑不会重复写审计。
    """
    fixed = 0
    with system_session() as s:
        rows = s.execute(
            select(LexAlias.id, LexAlias.status, LexEntity.status).join(
                LexEntity, LexEntity.id == LexAlias.entity_id
            )
        ).all()

        for alias_id, alias_status, entity_status in rows:
            target = "active" if entity_status in RETRIEVABLE else "deprecated"
            if alias_status == target:
                continue
            s.get(LexAlias, alias_id).status = target
            fixed += 1

        if fixed:
            s.add(
                LexAudit(
                    actor="alias-align",
                    action="alias_status_align",
                    target="lex_alias",
                    payload={"fixed": fixed, "rule": "alias 跟随 entity 状态"},
                )
            )

    if fixed:
        log.info("别名状态对齐：修正 {} 条（跟随实体状态）", fixed)
    return fixed
