"""导入别名种子（`legacy/evidence/questions/gold_set/alias_seed.json`）。

别名不是猜出来的，是**用户说法**：`江浙沪 → 华东`、`已妥投 → 已完成`、`黑卡会员 → 铂金会员`。
进词典后由 AC 直接精确命中，比模糊匹配可靠得多 —— 模糊匹配只兜没有别名的情况。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from db.models import LexAlias, LexEntity  # noqa: E402
from db.session import system_session  # noqa: E402
from lexicon.store import build_snapshot  # noqa: E402

SEED = (
    Path(__file__).resolve().parents[1]
    / "legacy" / "evidence" / "questions" / "gold_set" / "alias_seed.json"
)


def load(path: Path = SEED) -> int:
    seed = json.loads(path.read_text(encoding="utf-8"))
    added = skipped = 0

    with system_session() as s:
        for alias, payload in seed.items():
            canonical = payload.get("canonical")
            entity = (
                s.query(LexEntity)
                .filter(LexEntity.entity_type == "value")
                .filter(LexEntity.name.endswith(f"={canonical}"))
                .first()
            )
            if entity is None:
                print(f"跳过 {alias}→{canonical}：词典里没有这个取值")
                skipped += 1
                continue
            exists = (
                s.query(LexAlias)
                .filter_by(entity_id=entity.id, alias=alias, alias_type="value")
                .one_or_none()
            )
            if exists is None:
                s.add(
                    LexAlias(
                        entity_id=entity.id, alias=alias, alias_type="value",
                        weight=1.0, source="seed",
                    )
                )
                added += 1
            else:
                skipped += 1

    print(f"别名种子：新增 {added}，已存在/缺条目 {skipped}")
    if added:
        b = build_snapshot(created_by="alias-seed", note="导入别名种子")
        print(f"快照 {b.snapshot_id}（{b.entity_count} 条）")
    return added


if __name__ == "__main__":
    load()
