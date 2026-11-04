"""回放命令。

用法：
    python tools/replay_cli.py --ids A01 B04 C05 --repeat 2
    python tools/replay_cli.py --full --name s2-full

⚠️ 全量 34 题约 8~10 万 token。改一个变量跑一次，别"先全量再回头补"。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from db.models import QueryTrace  # noqa: E402
from db.session import system_session  # noqa: E402
from engine.replay import replay  # noqa: E402


def count_traces() -> int:
    with system_session() as s:
        return s.query(QueryTrace).count()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", nargs="*", default=None, help="只跑指定题号")
    ap.add_argument("--repeat", type=int, default=1, help="每题重复次数（查确定性用 2）")
    ap.add_argument("--name", default="cli-replay")
    ap.add_argument("--json", action="store_true", help="额外输出 JSON 摘要")
    args = ap.parse_args()

    before = count_traces()
    summary = replay(ids=args.ids, repeat=args.repeat, name=args.name)
    after = count_traces()

    print("=" * 64)
    print(
        f"题数 {summary.total} · 正确 {summary.correct} · 错误 {summary.wrong} · "
        f"执行失败 {summary.exec_failed} · 守卫拦截 {summary.guard_failed} · 调用失败 {summary.call_failed}"
    )
    print(f"有效准确率 {summary.accuracy:.2%}（分母已剔除调用失败）· 确定性 {summary.deterministic}")
    print(f"新增痕迹 {after - before} 条 · run_id={summary.run_id}")
    print("=" * 64)

    for item in summary.items:
        if item.verdict == "correct":
            continue
        print(f"\n[{item.qid}] {item.verdict} ({item.error_type or '-'})")
        print(f"  问题：{item.question}")
        print(f"  生成：{(item.generated_sql or '').strip()[:300]}")
        print(f"  金标准：{item.gold_sql.strip()[:300]}")

    if args.json:
        out = Path("data") / f"replay_{args.name}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            json.dumps(summary.to_dict(with_rows=True), ensure_ascii=False, indent=2, default=str),
            encoding="utf-8",
        )
        print(f"\nJSON → {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
