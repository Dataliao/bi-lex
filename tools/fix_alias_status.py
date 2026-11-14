"""CLI：把别名状态对齐到所属实体（逻辑在 `lexicon.alias_seed.align_alias_status`）。

为什么需要它：`load_alias_seed` 直接 insert 别名时不写 `status`，列默认是 `candidate`，
而 `load_snapshot` 只收可检索状态 —— 别名就成了"库里有、检索里没有"。
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lexicon.alias_seed import align_alias_status  # noqa: E402


def main() -> int:
    fixed = align_alias_status()
    print(f"别名状态对齐：修正 {fixed} 条")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
