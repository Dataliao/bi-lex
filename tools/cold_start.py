"""冷启动一条龙：建表 → 画像 → 词典（候选/放行/别名/快照）→ 题库。

为什么需要这个脚本：
启动自举只覆盖"系统表 + 画像"两件必须在线完成的事（它们决定服务能不能起来）；
词典与题库属于**内容**，放行要人判断，不该在每次启动时自动跑 —— 但新机器上如果漏了，
表现是"服务启动成功、每个问题都答得像瞎猜"，很难联想到少了这几步。

词典那一步与前端"构建词典"按钮走的是**同一个入口**（`lexicon.build.build_lexicon`），
所以页面上点出来的结果与这里跑出来的完全一致。

用法：
    python tools/cold_start.py                # 开发/测试环境（含开发期放行）
    python tools/cold_start.py --no-promote   # 不放行，只灌候选（生产首次上线用）
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from db.session import dispose_all  # noqa: E402
from telemetry.logger import get_logger  # noqa: E402

log = get_logger(__name__)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="cold_start.py", description="bi-lex 冷启动一条龙")
    ap.add_argument(
        "--no-promote",
        action="store_true",
        help="不执行开发期放行（candidate 不进快照，检索仍然为空）",
    )
    args = ap.parse_args(argv)

    # 1. 系统表（幂等：缺才建）
    from db.bootstrap import ensure_system_tables

    tables = ensure_system_tables()
    print(f"[1/5] 系统表：已存在 {len(tables.existing)}/{tables.total}，本次新建 {len(tables.created)}")

    # 2. 画像（幂等：有快照就跳过）
    from profile.coldstart import ensure_profile

    profile = ensure_profile()
    print(
        f"[2/5] 画像：{'跳过' if profile.skipped else '新建'} "
        f"snapshot={profile.snapshot_id} 表={profile.tables} 列={profile.columns}"
    )

    # 3-4. 词典：一次调用走完 候选 → 放行 → 别名 → 状态对齐 → 快照（与页面按钮同一入口）
    from lexicon.build import BuildBusy, BuildError, build_lexicon

    try:
        built = build_lexicon(
            promote=not args.no_promote,
            operator="cold-start",
            reason="冷启动构建",
        )
    except (BuildBusy, BuildError) as exc:
        print(f"[3/5] 词典：构建失败 {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(
        f"[3/5] 词典：快照 {built.snapshot_id} 条目 {built.entity_count} "
        f"新建 {built.created} 放行 {built.promoted} 别名 +{built.aliases_added} "
        f"修正 {built.alias_fixed} 耗时 {built.duration_ms}ms"
    )
    if args.no_promote:
        print("[4/5] 放行：已跳过（--no-promote），候选不进检索 —— 生产首次上线属预期")

    # 5. 题库（34 题，带指纹校验与 upsert）
    from tools.load_gold import load as load_gold

    try:
        total = load_gold()
    except (FileNotFoundError, SystemExit) as exc:
        print(f"[5/5] 题库：导入失败 {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(f"[5/5] 题库：{total} 题")

    dispose_all()
    print("冷启动完成：可以直接 python main.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
