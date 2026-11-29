"""`lexicon *`：把画像里的列名/注释做成业务术语，再决定哪些能进快照。

三个动作对应知识上线的三个阶段：
    bootstrap  画像 → 候选条目（**一律 candidate**，此时检索看不到）
    promote    开发期放行 candidate → active（生产改走变更集签署）
    snapshot   物化快照并切指针（切指针这一刻，新知识才真正上线）
"""

from __future__ import annotations

import argparse


def bootstrap(args: argparse.Namespace) -> int:
    from lexicon.bootstrap import bootstrap_from_profile
    from profile.service import latest_schema_id

    snapshot_id = args.snapshot or latest_schema_id()
    if snapshot_id is None:
        print("还没有画像快照，先跑 profile run")
        return 1
    b = bootstrap_from_profile(snapshot_id)
    print(
        f"快照 {b.snapshot_id}：{b.entity_count} 条"
        f"（术语 {len(b.terms)} / 取值 {len(b.values)} / 关系 {len(b.relations)}）"
    )
    return 0


def promote(args: argparse.Namespace) -> int:
    from lexicon.store import build_snapshot, promote_all

    n = promote_all(reason=args.reason or "开发期放行")
    if n:
        build_snapshot(created_by="promote", note=f"放行 {n} 条后重建")
    print(f"放行 {n} 条")
    return 0


def snapshot(_: argparse.Namespace) -> int:
    from lexicon.store import build_snapshot

    b = build_snapshot(created_by="cli", note="手动物化")
    print(f"快照 {b.snapshot_id}：{b.entity_count} 条 / hash {b.content_hash[:12]}")
    return 0


def register(sub: argparse._SubParsersAction) -> None:  # noqa: SLF001
    lexicon = sub.add_parser("lexicon", help="词典构建 / 放行 / 快照")
    lex_sub = lexicon.add_subparsers(dest="action", required=True)

    b = lex_sub.add_parser("bootstrap")
    b.add_argument("--snapshot", type=int, default=None)
    b.set_defaults(func=bootstrap)

    pr = lex_sub.add_parser("promote")
    pr.add_argument("--reason", default="")
    pr.set_defaults(func=promote)

    lex_sub.add_parser("snapshot").set_defaults(func=snapshot)
