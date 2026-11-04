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


def _evolve_signals(args: argparse.Namespace) -> int:
    """看信号：哪类信号、多少条、会不会变成候选。"""
    from engine.evolution.signals import extract, score_signals

    signals = score_signals(extract(limit=args.limit))
    if not signals:
        print("没有信号（query_trace 为空，或链路还没产生可用的痕迹）")
        return 0
    print(f"{len(signals)} 条信号（已按 权重×频次×列权重 排序）：")
    for sig in signals[: args.top]:
        detail = sig.detail or {}
        print(
            f"  {sig.weight:5.2f}  {sig.kind:20s} {(sig.table or '-')}.{sig.column or '-'} "
            f"{sig.alias or ''} 频次={detail.get('freq')} ｜ {(sig.question or '')[:34]}"
        )
    actionable = [s for s in signals if s.kind in ("repair_success", "explicit_correction")]
    print(f"\n可自动成候选：{len(actionable)} 条（其余 {len(signals) - len(actionable)} 条只进复核队列）")
    return 0


def _evolve_propose(args: argparse.Namespace) -> int:
    from engine.evolution.signals import extract, propose, score_signals, write_candidates

    proposals = propose(score_signals(extract(limit=args.limit)), min_score=args.min_score)
    if not proposals:
        print("没有达到阈值的候选")
        return 0
    for prop in proposals:
        print(f"  候选 {prop.score:.2f}  {prop.name} + 别名「{prop.alias}」 ｜ {prop.reason}")
    if args.write:
        written = write_candidates(proposals)
        print(f"\n已写入 {len(written)} 条 candidate 别名（不会进快照，需走变更集签署）")
    else:
        print("\n（未写库。加 --write 才写入 candidate）")
    return 0


def _evolve_changeset(args: argparse.Namespace) -> int:
    from engine.evolution.signals import extract, propose, score_signals
    from engine.evolution.changeset import from_proposals

    proposals = propose(score_signals(extract(limit=args.limit)), min_score=args.min_score)
    if not proposals:
        print("没有可用的候选，变更集未创建")
        return 1
    cs_id = from_proposals(args.title, proposals)
    print(f"变更集 {cs_id} 已创建（draft）：{len(proposals)} 条候选")
    print("下一步：python tools/cli.py evolve replay --id", cs_id)
    return 0


def _evolve_replay(args: argparse.Namespace) -> int:
    from engine.evolution.changeset import replay

    outcome = replay(args.id, limit=args.limit)
    print(f"回放 {outcome.run_id} · 题数 {outcome.total} · 结论 {outcome.verdict}")
    print(f"  {outcome.detail.get('note', '')}")
    print(f"  题号 {', '.join(outcome.qids) or '（无）'}")
    for item in outcome.items:
        print(f"    {item['qid']}: {item['verdict_before']} → {item['verdict_after']}")
    return 0 if outcome.verdict != "reject" else 2


def _evolve_sign(args: argparse.Namespace) -> int:
    from engine.evolution.changeset import sign

    try:
        result = sign(args.id, operator=args.operator)
    except RuntimeError as exc:
        print(f"不能签署：{exc}")
        return 1
    print(f"已签署：快照 {result['snapshot_id']}，落库 {result['applied']} 条变更")
    return 0


def _evolve_rollback(args: argparse.Namespace) -> int:
    from engine.evolution.changeset import rollback

    try:
        result = rollback(args.id, operator=args.operator)
    except RuntimeError as exc:
        print(f"不能回滚：{exc}")
        return 1
    print(
        f"已回滚：快照回到 {result['snapshot_id']}，撤销 {result['reverted']} 条，"
        f"补偿变更集 {result['compensation_changeset_id']}"
    )
    return 0


def _evolve_equivalence(args: argparse.Namespace) -> int:
    from engine.evolution.changeset import equivalence_check

    result = equivalence_check(args.id)
    print(f"基线快照 {result['base_snapshot']} · overlay 指纹 {result['overlay_fingerprint']}")
    print("空变更集等价性：" + ("通过" if result["same_content"] else "不通过"))
    return 0 if result["same_content"] else 1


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

    evolve = sub.add_parser("evolve")
    ev_sub = evolve.add_subparsers(dest="action", required=True)

    ev_sig = ev_sub.add_parser("signals")
    ev_sig.add_argument("--limit", type=int, default=500)
    ev_sig.add_argument("--top", type=int, default=15)
    ev_sig.set_defaults(func=_evolve_signals)

    ev_prop = ev_sub.add_parser("propose")
    ev_prop.add_argument("--limit", type=int, default=500)
    ev_prop.add_argument("--min-score", type=float, default=0.4)
    ev_prop.add_argument("--write", action="store_true")
    ev_prop.set_defaults(func=_evolve_propose)

    ev_cs = ev_sub.add_parser("changeset")
    ev_cs.add_argument("--title", default="自动生成的变更集")
    ev_cs.add_argument("--limit", type=int, default=500)
    ev_cs.add_argument("--min-score", type=float, default=0.4)
    ev_cs.set_defaults(func=_evolve_changeset)

    ev_rep = ev_sub.add_parser("replay")
    ev_rep.add_argument("--id", type=int, required=True)
    ev_rep.add_argument("--limit", type=int, default=8)
    ev_rep.set_defaults(func=_evolve_replay)

    ev_sign = ev_sub.add_parser("sign")
    ev_sign.add_argument("--id", type=int, required=True)
    ev_sign.add_argument("--operator", default="cli")
    ev_sign.set_defaults(func=_evolve_sign)

    ev_rb = ev_sub.add_parser("rollback")
    ev_rb.add_argument("--id", type=int, required=True)
    ev_rb.add_argument("--operator", default="cli")
    ev_rb.set_defaults(func=_evolve_rollback)

    ev_eq = ev_sub.add_parser("equivalence")
    ev_eq.add_argument("--id", type=int, required=True)
    ev_eq.set_defaults(func=_evolve_equivalence)

    sub.add_parser("verify").set_defaults(func=_verify)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
