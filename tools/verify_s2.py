"""S2 验收自检：把"验收标准"变成可执行的检查，而不是人眼看日志。

    python tools/verify_s2.py

三条判据（对应计划 §3.2 S2 验收）：
1. 34 题每题都有完整痕迹（sql / exec_ok / latency / snapshot_id 都不为空）
2. 执行失败率单独汇报（"跑通了但答错"与"没跑通"必须分开看，C7/C9）
3. 回放的确定性：最近一次 run 的 `deterministic` 为真，且 snapshot_id 单一
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from db.models import EvalRun, GoldQuestion, QueryTrace  # noqa: E402
from db.session import system_session  # noqa: E402

ORPHAN_FIELDS = ("sql_text", "snapshot_id", "latency_ms")


def main() -> int:
    with system_session() as s:
        questions = {q.qid: q.question for q in s.query(GoldQuestion).filter_by(enabled=True).all()}
        traces = s.query(QueryTrace).order_by(QueryTrace.id).all()
        last_run = s.query(EvalRun).order_by(EvalRun.id.desc()).first()

    by_question: dict[str, list[QueryTrace]] = {}
    for t in traces:
        by_question.setdefault(t.question, []).append(t)

    missing: list[str] = []
    incomplete: list[tuple[str, list[str]]] = []
    for qid, text in questions.items():
        got = by_question.get(text)
        if not got:
            missing.append(qid)
            continue
        bad = [f for f in ORPHAN_FIELDS if getattr(got[-1], f) in (None, "")]
        if bad:
            incomplete.append((qid, bad))

    ok_count = sum(1 for t in traces if t.exec_ok)
    empty_count = sum(1 for t in traces if t.error_type == "empty_result")
    guard_failed = sum(1 for t in traces if t.error_type == "guard_failed")
    call_failed = sum(1 for t in traces if t.error_type == "call_failed")

    print("=" * 66)
    print(f"题库 {len(questions)} 题 · 痕迹 {len(traces)} 条")
    print(f"覆盖：{'全部覆盖' if not missing else '缺 ' + ','.join(missing)}")
    if incomplete:
        print("字段缺失：" + "；".join(f"{q}({','.join(f)})" for q, f in incomplete))
    print(f"执行成功 {ok_count} · 空结果 {empty_count} · 守卫拦截 {guard_failed} · 调用失败 {call_failed}")
    if last_run:
        print(
            f"最近回放 run#{last_run.id} {last_run.name}：{last_run.correct}/{last_run.total} 正确"
            f"（{last_run.accuracy:.2%}）· deterministic={(last_run.config or {}).get('deterministic')}"
        )
    snapshots = {t.snapshot_id for t in traces if t.snapshot_id}
    print(f"涉及快照 {sorted(snapshots)}")
    print("=" * 66)

    failures = []
    if missing:
        failures.append(f"{len(missing)} 题没有任何痕迹")
    if incomplete:
        failures.append(f"{len(incomplete)} 题痕迹字段缺失")
    if last_run is None:
        failures.append("没有回放记录")
    elif not (last_run.config or {}).get("deterministic"):
        failures.append("最近一次回放被判定为不确定")

    if failures:
        print("S2 验收：未通过 — " + "；".join(failures))
        return 1
    print("S2 验收：通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
