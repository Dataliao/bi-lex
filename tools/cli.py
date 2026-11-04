"""统一命令行入口。

    python tools/cli.py source check          # 连通性 + 只读自检
    python tools/cli.py profile run           # 采集结构 + 事实 + 关系
    python tools/cli.py lexicon bootstrap     # 画像 → 词典条目（一律 candidate）
    python tools/cli.py lexicon promote       # 开发期放行 candidate → active
    python tools/cli.py lexicon snapshot      # 物化快照并切指针
    python tools/cli.py ask "问题"             # 单题问答
    python tools/cli.py replay --ids A01 B04  # 回放
    python tools/cli.py verify                # 阶段自检

每个子命令只做一件事，参数尽量少 —— 命令行是排障入口，不是配置中心。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def _source_check(_: argparse.Namespace) -> int:
    from profile.source import check_source

    c = check_source()
    print(f"可达={c.reachable} 方言={c.dialect} 版本={c.server_version}")
    print(f"身份={c.identity} 只读账号={c.readonly}")
    for w in c.warnings:
        print(f"⚠ {w}")
    return 0


def _profile_run(args: argparse.Namespace) -> int:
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


def _lexicon_bootstrap(args: argparse.Namespace) -> int:
    from lexicon.bootstrap import bootstrap_from_profile
    from profile.service import latest_schema_id

    snapshot_id = args.snapshot or latest_schema_id()
    if snapshot_id is None:
        print("还没有画像快照，先跑 profile run")
        return 1
    b = bootstrap_from_profile(snapshot_id)
    print(f"快照 {b.snapshot_id}：{b.entity_count} 条（术语 {len(b.terms)} / 取值 {len(b.values)} / 关系 {len(b.relations)}）")
    return 0


def _lexicon_promote(args: argparse.Namespace) -> int:
    from lexicon.store import build_snapshot, promote_all

    n = promote_all(reason=args.reason or "开发期放行")
    if n:
        build_snapshot(created_by="promote", note=f"放行 {n} 条后重建")
    print(f"放行 {n} 条")
    return 0


def _lexicon_snapshot(_: argparse.Namespace) -> int:
    from lexicon.store import build_snapshot

    b = build_snapshot(created_by="cli", note="手动物化")
    print(f"快照 {b.snapshot_id}：{b.entity_count} 条 / hash {b.content_hash[:12]}")
    return 0


def _ask(args: argparse.Namespace) -> int:
    from engine.pipeline import answer

    a = answer(" ".join(args.question))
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


def _replay(args: argparse.Namespace) -> int:
    from engine.replay import replay

    s = replay(ids=args.ids, repeat=args.repeat, name=args.name)
    print(
        f"{s.correct}/{s.total} 正确 · 错误 {s.wrong} · 执行失败 {s.exec_failed} · "
        f"守卫拦截 {s.guard_failed} · 调用失败 {s.call_failed} · 确定性 {s.deterministic}"
    )
    return 0


def _verify(_: argparse.Namespace) -> int:
    from tools.verify_s7 import main as verify_main

    return verify_main()


def _fix_register(args: argparse.Namespace) -> int:
    """登记一条"已确认 SQL"（走 candidate，不放行）。S8 的正规入口是变更集。"""
    from engine.deterministic import register_metric

    entity_id = register_metric(
        name=args.name, question_pattern=args.question, sql_template=args.sql,
    )
    print(f"已登记 metric id={entity_id}（状态 candidate，需要 promote 后才会进快照）")
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="bi-lex")
    sub = ap.add_subparsers(dest="group", required=True)

    source = sub.add_parser("source").add_subparsers(dest="action", required=True)
    source.add_parser("check").set_defaults(func=_source_check)

    profile = sub.add_parser("profile").add_subparsers(dest="action", required=True)
    p_run = profile.add_parser("run")
    p_run.add_argument("--name", default="business_v2")
    p_run.set_defaults(func=_profile_run)

    lexicon = sub.add_parser("lexicon").add_subparsers(dest="action", required=True)
    b = lexicon.add_parser("bootstrap")
    b.add_argument("--snapshot", type=int, default=None)
    b.set_defaults(func=_lexicon_bootstrap)
    pr = lexicon.add_parser("promote")
    pr.add_argument("--reason", default="")
    pr.set_defaults(func=_lexicon_promote)
    lexicon.add_parser("snapshot").set_defaults(func=_lexicon_snapshot)

    ask = sub.add_parser("ask")
    ask.add_argument("question", nargs="+")
    ask.set_defaults(func=_ask)

    replay = sub.add_parser("replay")
    replay.add_argument("--ids", nargs="*", default=None)
    replay.add_argument("--repeat", type=int, default=1)
    replay.add_argument("--name", default="cli-replay")
    replay.set_defaults(func=_replay)

    fix = sub.add_parser("fixed")
    fix_sub = fix.add_subparsers(dest="action", required=True)
    reg = fix_sub.add_parser("register")
    reg.add_argument("--name", required=True)
    reg.add_argument("--question", required=True)
    reg.add_argument("--sql", required=True)
    reg.set_defaults(func=_fix_register)

    sub.add_parser("verify").set_defaults(func=_verify)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
