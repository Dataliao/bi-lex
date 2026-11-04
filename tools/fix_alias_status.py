"""一次性数据修正：把历史别名的状态对齐到它所属实体的状态。

背景（S8 验收④的前置）：`build_snapshot` 过去只按 `status != 'deprecated'` 收别名，
而 `add_alias` 默认写 `candidate` —— 于是 396 条"候选别名"从 S2 起就一直在快照里。
状态与事实不符，且会让 S8 产生的候选别名**直通线上**。

现在规则改为：别名状态跟随实体（`transition()` 里同步）。
本脚本把存量对齐一次：实体是 active 的，别名也置 active，并留审计。

幂等：重复跑不会重复写审计。
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402

from db.models import LexAlias, LexAudit, LexEntity  # noqa: E402
from db.session import system_session  # noqa: E402
from lexicon.state import RETRIEVABLE  # noqa: E402
from telemetry.logger import get_logger  # noqa: E402

log = get_logger(__name__)


def main() -> int:
    with system_session() as s:
        rows = s.execute(
            select(LexAlias.id, LexAlias.alias, LexAlias.status, LexEntity.status)
            .join(LexEntity, LexEntity.id == LexAlias.entity_id)
        ).all()

        fixed = 0
        for alias_id, alias, alias_status, entity_status in rows:
            target = "active" if entity_status in RETRIEVABLE else "deprecated"
            if alias_status == target:
                continue
            s.get(LexAlias, alias_id).status = target
            fixed += 1

        if fixed:
            s.add(
                LexAudit(
                    actor="migration",
                    action="alias_status_align",
                    target="lex_alias",
                    payload={"fixed": fixed, "rule": "alias 跟随 entity 状态"},
                )
            )

    total = len(rows)
    print(f"别名 {total} 条，修正 {fixed} 条，已对齐 {total - fixed} 条")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
