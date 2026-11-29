"""`profile run`：扫业务库元数据，产出一张结构快照（表 / 列 / 枚举 / 关系）。

快照按内容 hash 去重：结构没变就复用上一张，不产生"看起来更新了其实一样"的噪音。
"""

from __future__ import annotations

import argparse
import json


def run(args: argparse.Namespace) -> int:
    from profile.collector import run_profile

    r = run_profile(args.name)
    print(json.dumps(
        {
            "snapshot_id": r.snapshot_id,
            "reused": r.reused,
            "tables": r.stats["tables"],
            "columns": r.stats["columns"],
            "relations": r.stats["relations"],
            "quality_score": r.stats["quality_score"],
            "hash": r.stats["content_hash"][:16],
        },
        ensure_ascii=False,
        indent=2,
    ))
    return 0


def register(sub: argparse._SubParsersAction) -> None:  # noqa: SLF001
    profile = sub.add_parser("profile", help="画像采集")
    profile_sub = profile.add_subparsers(dest="action", required=True)
    p_run = profile_sub.add_parser("run")
    p_run.add_argument("--name", default=None, help="数据源标签，默认取配置里的业务库名")
    p_run.set_defaults(func=run)
