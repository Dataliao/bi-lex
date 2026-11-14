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


def _maintain_patrol(args: argparse.Namespace) -> int:
    from engine.patrol import run as run_patrol

    report = run_patrol(dry_run=args.dry_run)
    tag = "（试运行，未写库）" if report.dry_run else ""
    print(f"巡检 {report.today}{tag}：检查 {report.checked} 条")
    print(f"  标记 stale {len(report.stale_marked)} 条（仍留在召回池，权重降低）")
    for name in report.stale_marked[:10]:
        print(f"    - {name}")
    print(f"  即将到期 {len(report.due_soon)} 条")
    print(f"  进复核队列 {len(report.review_queued)} 条")
    if report.snapshot_rebuilt:
        print(f"  已重建快照 {report.snapshot_rebuilt}")
    return 0


def _maintain_verify(args: argparse.Namespace) -> int:
    from engine.patrol import verify

    result = verify(args.entity, operator=args.operator, valid_days=args.valid_days)
    print(
        f"已核验 entity {result['entity_id']}：{result['status_before']} → {result['status_after']}，"
        f"核验日 {result['verified_at']}"
    )
    return 0


def _maintain_queue(args: argparse.Namespace) -> int:
    from engine.patrol import resolve_review, review_queue

    if args.resolve is not None:
        resolve_review(args.resolve, operator=args.operator, note=args.note or "")
        print(f"已标记 entity {args.resolve} 复核完成")
        return 0
    rows = review_queue()
    if not rows:
        print("复核队列为空")
        return 0
    print(f"{len(rows)} 条待复核：")
    for r in rows:
        print(
            f"  entity {r['entity_id']:>4}  {r['name']}  命中 {r['hits']} 次 / 失败 {r['bad']} 次"
            f"（{r['rate']:.0%}） 上次核验 {r['last_verified_at']} 下次 {r['next_due']}"
        )
    return 0


def _maintain_due(args: argparse.Namespace) -> int:
    from engine.patrol import due_report

    rows = due_report()
    expired = [r for r in rows if r["expired"]]
    overdue = [r for r in rows if r["days_overdue"] > 0 and not r["expired"]]
    print(f"到期清单：过期 {len(expired)} 条 · 超过复核周期 {len(overdue)} 条 · 总计 {len(rows)} 条")
    for r in rows[: args.top]:
        flag = "已过期" if r["expired"] else (f"超期 {r['days_overdue']} 天" if r["days_overdue"] > 0 else "正常")
        print(f"  {flag:>10}  {r['name']}  状态={r['status']}  下次核验 {r['next_due']}")
    return 0


def _audit_trace(args: argparse.Namespace) -> int:
    from engine.audit import trace_audit

    result = trace_audit(args.id)
    if result is None:
        print("trace 不存在")
        return 1
    print(f"[{result.created_at}] {result.question}")
    print(f"  路径={result.path} 执行={result.exec_ok} 错误={result.error_type} 快照={result.snapshot_id}")
    print(f"  SQL: {' '.join((result.sql or '').split())[:160]}")
    print(f"  命中条目 {len(result.hits)} 条：")
    for hit in result.hits:
        print(
            f"    entity {hit['entity_id']:>4}  {hit['name']}  当时版本 v{hit['version_no']}"
            f"（{hit['version_action']}@{hit['version_at']}）现在={hit['status_now']}"
        )
    if result.repairs:
        print("  修复动作：")
        for rep in result.repairs:
            print(f"    #{rep['attempt']} {rep['error_type']} → {rep['action']}（白名单={rep['whitelist_hit']}）")
    return 0


def _audit_entity(args: argparse.Namespace) -> int:
    from engine.audit import entity_profile, entity_traces

    profile = entity_profile(args.id)
    if profile is None:
        print("实体不存在")
        return 1
    print(f"entity {profile['entity_id']}  {profile['name']}")
    print(
        f"  状态={profile['status']} 版本={profile['version_no']} "
        f"核验于={profile['verified_at']} 有效期至={profile['valid_to']}"
    )
    print(f"  版本链 {len(profile['versions'])} 条 · 证据卡 {len(profile['evidences'])} 条 · 审计 {len(profile['audits'])} 条")
    traces = entity_traces(args.id, limit=args.top)
    print(f"  被引用 {len(traces)} 次（最近）：")
    for t in traces[: args.top]:
        print(f"    [{t['created_at']}] {'ok' if t['exec_ok'] else t['error_type']}  {t['question'][:40]}")
    return 0


def _audit_export(args: argparse.Namespace) -> int:
    from tools.export_audit import export

    path = export(args.out, kind=args.kind, limit=args.limit)
    print(f"已导出：{path}")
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

    maintain = sub.add_parser("maintain")
    mt_sub = maintain.add_subparsers(dest="action", required=True)
    mt_patrol = mt_sub.add_parser("patrol")
    mt_patrol.add_argument("--dry-run", action="store_true")
    mt_patrol.set_defaults(func=_maintain_patrol)
    mt_verify = mt_sub.add_parser("verify")
    mt_verify.add_argument("--entity", type=int, required=True)
    mt_verify.add_argument("--operator", default="cli")
    mt_verify.add_argument("--valid-days", type=int, default=None)
    mt_verify.set_defaults(func=_maintain_verify)
    mt_queue = mt_sub.add_parser("queue")
    mt_queue.add_argument("--resolve", type=int, default=None)
    mt_queue.add_argument("--operator", default="cli")
    mt_queue.add_argument("--note", default="")
    mt_queue.set_defaults(func=_maintain_queue)
    mt_due = mt_sub.add_parser("due")
    mt_due.add_argument("--top", type=int, default=15)
    mt_due.set_defaults(func=_maintain_due)

    audit = sub.add_parser("audit")
    au_sub = audit.add_subparsers(dest="action", required=True)
    au_trace = au_sub.add_parser("trace")
    au_trace.add_argument("--id", required=True)
    au_trace.set_defaults(func=_audit_trace)
    au_entity = au_sub.add_parser("entity")
    au_entity.add_argument("--id", type=int, required=True)
    au_entity.add_argument("--top", type=int, default=10)
    au_entity.set_defaults(func=_audit_entity)
    au_export = au_sub.add_parser("export")
    au_export.add_argument("--out", default="data/audit_export")
    au_export.add_argument("--kind", default="audits", choices=["audits", "queue", "due", "traces"])
    au_export.add_argument("--limit", type=int, default=1000)
    au_export.set_defaults(func=_audit_export)

    sub.add_parser("verify").set_defaults(func=_verify)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
