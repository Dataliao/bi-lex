"""`ask`：把主链路当命令行用。

打印 SQL、路径、修复动作与前 10 行结果。
"""

from __future__ import annotations

import argparse


def ask(args: argparse.Namespace) -> int:
    from engine.pipeline import answer

    a = answer(" ".join(args.question), channel="cli")
    print(f"SQL: {a.sql}\n")
    print(
        f"路径={a.path} 执行={a.exec_ok} 错误={a.error_type} 行数={len(a.rows)} "
        f"耗时={a.latency_ms}ms 修复={a.repair_count} token={a.token_in}+{a.token_out}"
    )
    for r in a.repairs:
        print(f"  修复[{r['attempt']}] {r['error_type']} → {r['action']}")
    if a.rows:
        print("列：" + " | ".join(a.columns))
        for row in a.rows[:10]:
            print(" | ".join("" if v is None else str(v) for v in row))
    return 0 if a.exec_ok else 1


def register(sub: argparse._SubParsersAction) -> None:  # noqa: SLF001
    ask_parser = sub.add_parser("ask", help="单题问答")
    ask_parser.add_argument("question", nargs="+")
    ask_parser.set_defaults(func=ask)
