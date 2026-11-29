"""`source check`：连得上吗、身份对不对、账号是不是只读。

排障第一步永远是这条 —— 后面所有阶段报的错，在库连不上/身份不一致时都是假的。
"""

from __future__ import annotations

import argparse


def run(_: argparse.Namespace) -> int:
    from profile.source import check_source

    c = check_source()
    print(f"可达={c.reachable} 方言={c.dialect} 版本={c.server_version}")
    print(f"身份={c.identity} 只读账号={c.readonly}")
    for w in c.warnings:
        print(f"⚠ {w}")
    return 0


def register(sub: argparse._SubParsersAction) -> None:  # noqa: SLF001
    source = sub.add_parser("source", help="连通性与身份自检")
    source_sub = source.add_subparsers(dest="action", required=True)
    source_sub.add_parser("check").set_defaults(func=run)
