"""统一命令行入口 —— **只负责"有哪些命令"**，不负责"命令做什么"。

    python tools/cli.py source check          # 连通性 + 只读自检
    python tools/cli.py profile run           # 采集结构 + 事实 + 关系
    python tools/cli.py lexicon bootstrap     # 画像 → 词典条目（一律 candidate）
    python tools/cli.py lexicon promote       # 开发期放行 candidate → active
    python tools/cli.py lexicon snapshot      # 物化快照并切指针
    python tools/cli.py ask "问题"             # 单题问答
    python tools/cli.py replay --ids A01 B04  # 回放
    python tools/cli.py verify                # 阶段自检

命令实现在 `tools/commands/<领域>.py`，每个模块自己声明参数（`register(sub)`）。
参数尽量少 —— 命令行是排障入口，不是配置中心。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# 允许 `python tools/cli.py ...` 直接跑：把仓库根放进 sys.path，
# 否则 `profile` 会命中标准库同名模块，报错还是误导性的。
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.commands import COMMANDS  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="bi-lex")
    sub = ap.add_subparsers(dest="group", required=True)
    for command in COMMANDS:
        command.register(sub)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
