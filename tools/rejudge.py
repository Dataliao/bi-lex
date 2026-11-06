"""重判：用已有 trace 重算准确率，**不调模型**。

为什么需要它：判定口径（严格字符串 vs 数值等价）会直接改变准确率数字，
但换口径不需要重新生成 SQL —— 每一题的 SQL 和结果都躺在 `query_trace` 里。
一次重判的成本是 0 token，而重跑一轮是 10 万。

用法：
    python tools/rejudge.py                # 用最近一轮（自动找最新 34 题）
    python tools/rejudge.py --since 19:00  # 只看今天 19:00 之后的痕迹

判定分三档，逐题透明列示，不做"错哪改哪"的暗箱：
    strict  严格：字符串逐格相同
    loose   数值等价：去掉 % 与千分位后逐格数值相同
    manual  需要人工裁决：题面与金标准冲突、或题面未要求的精度
"""

from __future__ import annotations

import argparse
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) in sys.path:
    sys.path.remove(str(ROOT))
sys.path.insert(0, str(ROOT))

from db.models import GoldQuestion, QueryTrace  # noqa: E402
from db.session import system_session  # noqa: E402
from engine.execute import execute  # noqa: E402
from engine.guard import allowed_tables  # noqa: E402
from engine.replay import _same_result  # noqa: E402
from profile.service import get_schema  # noqa: E402
from tools.diagnose_chain import _loose_equal  # noqa: E402


def _latest_trace(session, question: str, since: datetime) -> QueryTrace | None:
    return (
        session.query(QueryTrace)
        .filter(QueryTrace.question == question, QueryTrace.created_at >= since)
        .order_by(QueryTrace.id.desc())
        .first()
    )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", default=None, help="HH:MM，默认今天最近 2 小时")
    ap.add_argument("--out", default="data/rejudge")
    args = ap.parse_args()

    today = date.today()
    if args.since:
        hh, mm = args.since.split(":")
        since = datetime.combine(today, datetime.min.time()).replace(hour=int(hh), minute=int(mm))
    else:
        since = datetime.now() - timedelta(hours=2)

    allowed = allowed_tables(get_schema())
    rows: list[dict[str, Any]] = []

    with system_session() as s:
        golds = s.query(GoldQuestion).filter_by(enabled=True).order_by(GoldQuestion.qid).all()
        for g in golds:
            trace = _latest_trace(s, g.question, since)
            if trace is None:
                rows.append({"qid": g.qid, "state": "无痕迹", "sql": ""})
                continue
            strict = bool(trace.exec_ok and _same_result(trace.sql_text, g.gold_sql, allowed))
            if strict:
                rows.append({"qid": g.qid, "state": "strict", "sql": trace.sql_text})
                continue
            gold_res = execute(g.gold_sql)
            gen_res = execute(trace.sql_text) if trace.sql_text else None
            loose = bool(gen_res and gen_res.ok and gold_res.ok and _loose_equal(gen_res.rows, gold_res.rows))
            rows.append({
                "qid": g.qid,
                "state": "loose" if loose else "fail",
                "sql": trace.sql_text,
                "gen_rows": len(gen_res.rows) if gen_res and gen_res.ok else -1,
                "gold_rows": len(gold_res.rows) if gold_res.ok else -1,
            })

    strict_n = sum(1 for r in rows if r["state"] == "strict")
    loose_n = sum(1 for r in rows if r["state"] in ("strict", "loose"))
    missing = [r["qid"] for r in rows if r["state"] == "无痕迹"]

    out = [f"# 重判报告（{datetime.now():%Y-%m-%d %H:%M}，since {since:%H:%M}）", ""]
    out.append(f"- 题数 {len(rows)}（无痕迹 {len(missing)}）")
    out.append(f"- **严格 {strict_n}/{len(rows)} = {strict_n/len(rows):.2%}**")
    out.append(f"- **数值等价 {loose_n}/{len(rows)} = {loose_n/len(rows):.2%}**")
    out.append("")
    out.append("| 题号 | 判定 | 生成行 | 金标行 |")
    out.append("|---|---|---|---|")
    for r in rows:
        if r["state"] == "strict":
            continue
        out.append(f"| {r['qid']} | {r['state']} | {r.get('gen_rows', '-')} | {r.get('gold_rows', '-')} |")
    out.append("")
    out.append("**未通过且非格式原因的题，需逐题看 SQL：**")
    for r in rows:
        if r["state"] == "fail":
            out.append(f"- `{r['qid']}`：{' '.join((r['sql'] or '').split())[:180]}")

    Path(args.out).mkdir(parents=True, exist_ok=True)
    path = Path(args.out) / f"rejudge_{datetime.now():%Y%m%d_%H%M%S}.md"
    path.write_text("\n".join(out), encoding="utf-8")

    print("\n".join(out[:6]))
    print(f"\n非严格通过：{[ (r['qid'], r['state']) for r in rows if r['state'] != 'strict']}")
    print(f"报告：{path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
