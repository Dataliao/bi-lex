"""`fixed register`：登记一条"已确认 SQL"（确定性命中路径的知识来源）。

登记进来是 **candidate**：要走 promote 才进快照。这不是麻烦，是设计——
"已确认"意味着有人核对过，而核对动作本身必须留痕。
"""

from __future__ import annotations

import argparse


def register_metric(args: argparse.Namespace) -> int:
    from engine.deterministic import register_metric as _register

    entity_id = _register(
        name=args.name, question_pattern=args.question, sql_template=args.sql,
    )
    print(f"已登记 metric id={entity_id}（状态 candidate，需要 promote 后才会进快照）")
    return 0


def register(sub: argparse._SubParsersAction) -> None:  # noqa: SLF001
    fixed = sub.add_parser("fixed", help="已确认 SQL 的登记")
    fixed_sub = fixed.add_subparsers(dest="action", required=True)
    reg = fixed_sub.add_parser("register")
    reg.add_argument("--name", required=True)
    reg.add_argument("--question", required=True)
    reg.add_argument("--sql", required=True)
    reg.set_defaults(func=register_metric)
