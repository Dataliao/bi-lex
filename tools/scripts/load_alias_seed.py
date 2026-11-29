"""CLI：导入别名种子（逻辑在 `lexicon.alias_seed`，接口与脚本共用一份）。

灌完必须做两件事，否则别名"库里查得到、检索里看不见"：
1. 对齐别名状态（种子直接 insert，默认 candidate，不在 RETRIEVABLE 里）；
2. 重建快照（快照内容是冻结 JSON，读侧不会回查 `lex_alias`）。
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from lexicon.alias_seed import SEED, align_alias_status, load_alias_seed  # noqa: E402
from lexicon.store import build_snapshot  # noqa: E402


def load(path: Path = SEED) -> int:
    added = load_alias_seed(path)
    fixed = align_alias_status()
    print(f"别名种子：新增 {added}，状态对齐 {fixed} 条")
    if added or fixed:
        bundle = build_snapshot(created_by="alias-seed", note="导入别名种子")
        print(f"快照 {bundle.snapshot_id}（{bundle.entity_count} 条）")
    return added


if __name__ == "__main__":
    load()
