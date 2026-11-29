"""`verify`：结构自检（不花 token）。

核对项写在 `tools/scripts/verify_v2.py`：9 张表齐全、发布单行 current、
content 自洽、发布与画像是否同批。
"""

from __future__ import annotations

import argparse


def run(_: argparse.Namespace) -> int:
    from tools.scripts.verify_v2 import main as verify_main

    return verify_main()


def register(sub: argparse._SubParsersAction) -> None:  # noqa: SLF001
    sub.add_parser("verify", help="结构自检（零 token）").set_defaults(func=run)
