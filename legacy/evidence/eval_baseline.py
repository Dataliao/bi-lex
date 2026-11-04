#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""评测基线保存与回归对比。

回答的问题只有一个：**这次改动让哪几道题从"对"变成"错"**。
准确率掉 3 个百分点时，必须能立刻说出是哪几题、错在哪一档。

用法::

    # 1) 把某次评测定为基线（每个库一份，默认 data/eval/baseline/<db>.json）
    ./.venv/Scripts/python.exe scripts/eval_baseline.py save data/eval/runs/20261017_143000

    # 2) 改完 prompt / 召回逻辑，跑一次新评测，然后对比
    ./.venv/Scripts/python.exe scripts/eval_nl2sql_accuracy.py
    ./.venv/Scripts/python.exe scripts/eval_baseline.py diff data/eval/runs/20261018_091200

    # 退化时返回非零退出码（供 CI 使用）
    ./.venv/Scripts/python.exe scripts/eval_baseline.py diff <run> --strict

设计口径：

* 只比对**两边都有记录**的题。局部重跑（``--ids`` / ``--limit``）产生的
  题数差异记为"未覆盖"，绝不算成退化 —— 否则补跑一道题会报出满屏假退化。
* 退化 = 基线 ``correct`` 且本次非 ``correct``；改进相反。其余档位之间的
  迁移（例如 exec_error → wrong_result）单独归类，它们同样值得看。
* 基线内嵌判定与题集指纹，不和 ``summary.json`` 绑死，避免汇总与逐题记录
  不一致时对比错位。
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from eval_nl2sql_accuracy import EVAL_DIR, VERDICT_LABEL, load_records  # noqa: E402

BASELINE_DIR = EVAL_DIR / "baseline"
#: 表召回下降超过这个百分点就在对比里标红（噪声内的小幅波动不提示）
RECALL_WARN_DELTA = 3.0


def load_run(run_dir: Path) -> tuple[list[dict], dict]:
    """读取一次运行：逐题记录 + run_meta。记录缺失直接报错，不做猜测。"""
    if not run_dir.exists():
        raise SystemExit(f"目录不存在：{run_dir}")
    records = load_records(run_dir)
    if not records:
        raise SystemExit(f"{run_dir} 里没有 records.jsonl，或内容为空")
    meta_path = run_dir / "run_meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    return records, meta


def summarize_records(records: list[dict]) -> dict:
    """从逐题记录算汇总（不读 summary.json，避免两者不同步）。"""
    total = len(records)
    correct = sum(1 for r in records if r["verdict"] == "correct")
    scored = [r for r in records if r.get("golden_tables")]
    recall = (
        round(sum(r.get("table_recall") or 0.0 for r in scored) / len(scored) * 100, 2)
        if scored else None
    )
    return {
        "questions": total,
        "correct": correct,
        "accuracy": round(correct / total * 100, 2) if total else 0.0,
        "tokens": sum(r.get("usage", {}).get("total_tokens", 0) for r in records),
        "wall_seconds": round(sum(r.get("wall_seconds", 0.0) for r in records), 1),
        "table_recall": recall,
        "fallback": sum(1 for r in scored if r.get("recall_fallback")),
    }


def build_baseline(run_dir: Path) -> dict:
    records, meta = load_run(run_dir)
    summary = summarize_records(records)
    return {
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "source_run": str(run_dir),
        "db": meta.get("db", ""),
        "model": meta.get("model", ""),
        "transport": meta.get("transport", ""),
        "dialect": meta.get("dialect", ""),
        "summary": summary,
        "question_set": meta.get("question_set", {}),
        "verdicts": {r["id"]: r["verdict"] for r in records},
        "questions": {r["id"]: r["question"] for r in records},
        "missing_tables": {r["id"]: r.get("missing_tables") or [] for r in records},
    }


def cmd_save(args: argparse.Namespace) -> int:
    run_dir = Path(args.run)
    baseline = build_baseline(run_dir)
    out = Path(args.out) if args.out else BASELINE_DIR / f"{baseline['db'] or 'unknown'}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(baseline, ensure_ascii=False, indent=2), encoding="utf-8")
    summary = baseline["summary"]
    print(f"基线已保存：{out}")
    print(f"  {summary['correct']}/{summary['questions']} 题正确"
          f"（{summary['accuracy']}%）· 表召回 {summary['table_recall']}%"
          f" · 模型 {baseline['model'] or '-'}")
    qs = baseline.get("question_set") or {}
    if qs:
        print(f"  题集：v{qs.get('version')} / {qs.get('sha256')} / {qs.get('count')} 题")
    return 0


def _fmt_delta(before: float, after: float, unit: str = "pp") -> str:
    delta = after - before
    sign = "+" if delta > 0 else ("-" if delta < 0 else "±")
    body = f"{abs(delta):.2f}" if unit == "pp" else f"{abs(delta):.0f}"
    return f"{sign}{body}{unit}"


def cmd_diff(args: argparse.Namespace) -> int:
    run_dir = Path(args.run)
    records, meta = load_run(run_dir)
    db = meta.get("db", "")

    baseline_path = Path(args.baseline) if args.baseline else BASELINE_DIR / f"{db or 'unknown'}.json"
    if not baseline_path.exists():
        raise SystemExit(f"基线不存在：{baseline_path}\n先跑一次 `save <run_dir>` 建基线。")
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))

    base_verdicts: dict[str, str] = baseline.get("verdicts", {})
    cur_verdicts = {r["id"]: r["verdict"] for r in records}
    cur_by_id = {r["id"]: r for r in records}
    base_sum = baseline.get("summary", {})
    cur_sum = summarize_records(records)

    # 题集版本守卫：题面一改，同一道题的难度就变了，退化/修复的逐题对照
    # 会失去意义。这里只告警不阻断 —— 换题集后本来就要重建基线。
    base_qs = baseline.get("question_set") or {}
    cur_qs = meta.get("question_set") or {}
    if base_qs.get("sha256") and cur_qs.get("sha256") and base_qs["sha256"] != cur_qs["sha256"]:
        print("⚠ 题集版本不一致，逐题对照仅供参考：")
        print(f"  基线：v{base_qs.get('version')} / {base_qs.get('sha256')} / {base_qs.get('count')} 题")
        print(f"  本次：v{cur_qs.get('version')} / {cur_qs.get('sha256')} / {cur_qs.get('count')} 题")
        print("  建议：确认无误后用本次 run 重建基线。")

    common = [qid for qid in base_verdicts if qid in cur_verdicts]
    only_base = [qid for qid in base_verdicts if qid not in cur_verdicts]
    only_cur = [qid for qid in cur_verdicts if qid not in base_verdicts]

    regressed = [qid for qid in common
                 if base_verdicts[qid] == "correct" and cur_verdicts[qid] != "correct"]
    fixed = [qid for qid in common
             if base_verdicts[qid] != "correct" and cur_verdicts[qid] == "correct"]
    shifted = [qid for qid in common
               if base_verdicts[qid] != cur_verdicts[qid]
               and qid not in regressed and qid not in fixed]

    base_common_correct = sum(1 for qid in common if base_verdicts[qid] == "correct")
    cur_common_correct = sum(1 for qid in common if cur_verdicts[qid] == "correct")
    base_acc = round(base_common_correct / len(common) * 100, 2) if common else 0.0
    cur_acc = round(cur_common_correct / len(common) * 100, 2) if common else 0.0

    lines: list[str] = []
    lines.append(f"# 评测回归对比 · {db or '未知库'}")
    lines.append("")
    lines.append(f"- 基线：`{baseline_path}`"
                 f"（{baseline.get('created_at', '-')}，模型 `{baseline.get('model') or '-'}`）")
    lines.append(f"- 本次：`{run_dir}`（模型 `{meta.get('model') or '-'}`）")
    lines.append(f"- 可比题数：**{len(common)}** 道"
                 f"（基线 {len(base_verdicts)} / 本次 {len(cur_verdicts)}）")
    lines.append("")
    lines.append("| 指标 | 基线 | 本次 | 变化 |")
    lines.append("|---|---:|---:|---:|")
    lines.append(f"| 准确率 | {base_acc}% | {cur_acc}% | {_fmt_delta(base_acc, cur_acc)} |")
    lines.append(f"| 正确题数 | {base_common_correct}/{len(common)} | "
                 f"{cur_common_correct}/{len(common)} | "
                 f"{_fmt_delta(base_common_correct, cur_common_correct, ' 题')} |")

    base_recall = base_sum.get("table_recall")
    cur_recall = cur_sum.get("table_recall")
    if base_recall is not None and cur_recall is not None:
        lines.append(f"| 表级召回 | {base_recall}% | {cur_recall}% | "
                     f"{_fmt_delta(float(base_recall), float(cur_recall))} |")
    if base_recall is not None and cur_recall is not None \
            and float(cur_recall) < float(base_recall) - RECALL_WARN_DELTA:
        lines.append("")
        lines.append(f"> ⚠ 表级召回下降 {abs(float(cur_recall) - float(base_recall)):.2f}pp，"
                     "先查注入表集合，再怀疑模型。")

    lines.append("")
    lines.append(f"## 退化（基线正确 → 本次不正确）：{len(regressed)} 题")
    if regressed:
        lines.append("")
        lines.append("| 题号 | 基线 | 本次 | 原因 | 缺表 |")
        lines.append("|---|---|---|---|---|")
        for qid in regressed:
            rec = cur_by_id[qid]
            miss = "、".join(rec.get("missing_tables") or []) or "-"
            reason = (rec.get("verdict_reason") or "").replace("|", "/")[:90]
            lines.append(f"| {qid} | {VERDICT_LABEL.get(base_verdicts[qid], base_verdicts[qid])} "
                         f"| {VERDICT_LABEL.get(rec['verdict'], rec['verdict'])} "
                         f"| {reason} | {miss} |")
    else:
        lines.append("")
        lines.append("无。")

    lines.append("")
    lines.append(f"## 改进（基线不正确 → 本次正确）：{len(fixed)} 题")
    lines.append("")
    lines.append("、".join(fixed) if fixed else "无。")

    if shifted:
        lines.append("")
        lines.append(f"## 错误类型迁移（仍不正确，但失败环节变了）：{len(shifted)} 题")
        lines.append("")
        lines.append("| 题号 | 基线 | 本次 |")
        lines.append("|---|---|---|")
        for qid in shifted:
            lines.append(f"| {qid} | {VERDICT_LABEL.get(base_verdicts[qid], base_verdicts[qid])} "
                         f"| {VERDICT_LABEL.get(cur_verdicts[qid], cur_verdicts[qid])} |")

    if only_cur or only_base:
        lines.append("")
        lines.append("## 题集差异（不计入准确率对比）")
        lines.append("")
        if only_cur:
            lines.append(f"- 本次新增、基线没有：{'、'.join(only_cur)}")
        if only_base:
            lines.append(f"- 基线有、本次未跑：{'、'.join(only_base)}"
                         "（局部重跑的正常现象，不算退化）")

    report = "\n".join(lines) + "\n"
    out_path = Path(args.out) if args.out else run_dir / "diff_vs_baseline.md"
    out_path.write_text(report, encoding="utf-8")

    print(report)
    print(f"对比结果已写入：{out_path}")
    if regressed and args.strict:
        print(f"\n✗ 检出 {len(regressed)} 道退化题（--strict 生效，退出码 1）")
        return 1
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="评测基线保存与回归对比")
    sub = ap.add_subparsers(dest="command", required=True)

    p_save = sub.add_parser("save", help="把一次运行保存为基线")
    p_save.add_argument("run", help="run 目录（含 records.jsonl）")
    p_save.add_argument("--out", default="", help="基线文件路径，默认 data/eval/baseline/<db>.json")
    p_save.set_defaults(func=cmd_save)

    p_diff = sub.add_parser("diff", help="与基线对比，输出退化/改进题号")
    p_diff.add_argument("run", help="run 目录（含 records.jsonl）")
    p_diff.add_argument("--baseline", default="", help="基线文件路径，默认 data/eval/baseline/<db>.json")
    p_diff.add_argument("--out", default="", help="对比报告路径，默认 <run>/diff_vs_baseline.md")
    p_diff.add_argument("--strict", action="store_true", help="有退化题时返回退出码 1")
    p_diff.set_defaults(func=cmd_diff)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
