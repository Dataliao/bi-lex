"""小样本冒烟评测：跑几道题，与金标准 SQL 的实际结果逐行比对。

与旧的 `eval_run` 不同，这里不留痕到库（`query_trace` / `eval_run` 已随精简下线），
只把结果打到终端，用于改动后的快速回归。

用法：
    python tools/scripts/smoke_questions.py                # 默认 5 题
    python tools/scripts/smoke_questions.py --ids A01,E04  # 指定题
    python tools/scripts/smoke_questions.py --all          # 全 34 题
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from decimal import Decimal
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
# 必须插到 0 位：标准库自带 profile.py，若让标准库先于项目根被搜索，
# 会遮蔽本项目的 profile/ 包，报 "'profile' is not a package"。
# 本机 sys.path 里项目根被 .pth 追加在末位（index 8），所以不能"存在就跳过"。
sys.path.insert(0, str(ROOT))

from engine.execute import execute  # noqa: E402
from engine.pipeline import answer  # noqa: E402


def default_questions() -> Path:
    """按当前业务库名挑题库：`data/**/questions*.json` 里 `db` 字段等于执行库的那份。

    题库跟着库走，写死路径会在换库后拿错题 —— 金标准 SQL 跑在新库上必然失败，
    看起来像"系统坏了"，实际只是题不属于这个库。
    """
    from config.settings import settings

    db = settings.business_db_name
    candidates = [
        p for p in sorted(ROOT.glob("**/questions*.json"))
        if "node_modules" not in p.parts
    ]
    matched: list[Path] = []
    for path in candidates:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if str(payload.get("db") or "") in {db, ""} and payload.get("questions"):
            matched.append(path)
    if not matched:
        raise SystemExit(
            f"没有找到 `db={db}` 的题库。用 --questions 指定，或先为该库准备一份题库。"
        )
    # 同库多份时取问题最多的那份（通常是主评测集）
    return max(matched, key=lambda p: len(json.loads(p.read_text(encoding="utf-8"))["questions"]))


# 默认 5 题：覆盖简单聚合 / 自关联 / 占比 / 标量子查询 / TopN 四种形态
DEFAULT_IDS = ["A01", "B07", "E01", "E04", "A06"]


def _norm(value: Any) -> Any:
    """把结果单元格归一化，避免 Decimal/float/str 的表示差异造成假错。"""
    if value is None:
        return None
    if isinstance(value, (int, float, Decimal)):
        n = float(value)
        # 金额两位、比率多位；用 4 位小数吸收浮点误差
        return round(n, 4)
    if isinstance(value, str):
        s = value.strip()
        # 百分比：模型可能返回 12.34 或 '12.34%'
        if s.endswith("%"):
            try:
                return round(float(s[:-1]), 2)
            except ValueError:
                return s
        try:
            return round(float(s), 4)
        except ValueError:
            return s
    return value


def _rows(rows: list[list[Any]]) -> Counter:
    return Counter(tuple(_norm(c) for c in row) for row in rows)


def compare(
    got: list[list[Any]],
    gold: list[list[Any]],
    got_cols: list[str] | None = None,
    gold_cols: list[str] | None = None,
) -> tuple[bool, str]:
    """行集合比较：顺序不计。

    多给列不算错 —— 问题只要 3 列、答了 4 列，业务上照样能用。
    过去这种做法会被判成"值不同"，把 B05 这种完全正确的答案误判成错，
    所以这里加一层"投影比对"：把多出来的列逐个试掉，能对上就算值全等。
    """
    a, b = _rows(got), _rows(gold)
    if a == b:
        return True, "值全等"

    if len(got) != len(gold):
        return False, f"行数 {len(got)} vs 金标准 {len(gold)}"

    extra = len(got[0]) - len(gold[0]) if got and gold else 0
    if extra > 0:
        from itertools import combinations

        for drop in combinations(range(len(got[0])), extra):
            keep = [i for i in range(len(got[0])) if i not in drop]
            if _rows([[row[i] for i in keep] for row in got]) == b:
                names = [got_cols[i] for i in drop] if got_cols and len(got_cols) == len(got[0]) else [str(i) for i in drop]
                return True, f"值全等（多给了 {extra} 列：{'、'.join(names)}）"

    missing = b - a
    surplus = a - b
    return False, f"值不同：缺 {len(missing)} 行 / 多 {len(surplus)} 行"


def run(ids: list[str], questions: Path | None = None) -> int:
    path = questions or default_questions()
    data = json.loads(path.read_text(encoding="utf-8"))
    pool = {q["id"]: q for q in data["questions"]}
    picked = [pool[i] for i in ids if i in pool]

    from config.settings import settings

    print(f"评测 {len(picked)} 题 | 题库 {path.name} | 金标准 SQL 直接连 {settings.db_identity()} 执行\n")
    stats = {"right": 0, "wrong": 0, "failed": 0, "insufficient": 0}
    dumps: list[dict[str, Any]] = []

    for q in picked:
        qid, question = q["id"], q["question"]
        print(f"[{qid}] {question}")

        gold = execute(q["sql"])
        if not gold.ok:
            print(f"  ✗ 金标准 SQL 执行失败：{gold.error_message[:120]}")
            stats["failed"] += 1
            continue

        same = False
        t0 = time.perf_counter()
        ans = answer(question, persist=False, channel="test", qid=qid)
        wall = int((time.perf_counter() - t0) * 1000)

        if ans.insufficient:
            print(f"  ⚠ 主动认输（insufficient）| {ans.latency_ms}ms")
            stats["insufficient"] += 1
        elif not ans.exec_ok:
            print(f"  ✗ 执行失败 [{ans.error_type}] {str(ans.error_message)[:120]}")
            print(f"    SQL: {ans.sql[:200]}")
            stats["failed"] += 1
        else:
            same, why = compare(ans.rows, gold.rows, ans.columns, gold.columns)
            mark = "✓" if same else "✗"
            print(
                f"  {mark} {why} | {len(ans.rows)} 行（金标准 {len(gold.rows)}）"
                f" | {ans.latency_ms}ms 墙钟 {wall}ms | 修复 {ans.repair_count} 次"
                f" | token {ans.token_in}+{ans.token_out}"
            )
            print(f"    hits: {', '.join(ans.hits[:6]) or '(无)'}")
            print(f"    SQL: {' '.join(ans.sql.split())[:220]}")
            if not same:
                print(f"    首行 got : {ans.rows[0] if ans.rows else None}")
                print(f"    首行 gold: {gold.rows[0] if gold.rows else None}")
            stats["right" if same else "wrong"] += 1

        dumps.append({"id": qid, "question": question, "sql": ans.sql,
                      "verdict": "insufficient" if ans.insufficient else (
                          "failed" if not ans.exec_ok else ("right" if same else "wrong")),
                      "rows": len(ans.rows), "gold_rows": len(gold.rows),
                      "latency_ms": ans.latency_ms, "repairs": ans.repairs})
        print()

    total = sum(stats.values())
    print("=" * 62)
    print(
        f"结果：{stats['right']}/{total} 正确 · 错 {stats['wrong']} · "
        f"失败 {stats['failed']} · 认输 {stats['insufficient']}"
    )
    out = ROOT / "legacy" / "archive" / "smoke_last.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(dumps, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"明细已写入 {out.relative_to(ROOT)}")
    return 0 if stats["right"] == total else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", default="", help="逗号分隔的题号，如 A01,E04")
    ap.add_argument("--all", action="store_true", help="跑题库里的全部题目")
    ap.add_argument(
        "--questions", default=None,
        help="题库 JSON 路径；默认按当前 MYSQL_DATABASE 自动匹配",
    )
    args = ap.parse_args()

    questions = Path(args.questions) if args.questions else None
    path = questions or default_questions()
    data = json.loads(path.read_text(encoding="utf-8"))
    if args.all:
        ids = [q["id"] for q in data["questions"]]
    elif args.ids:
        ids = [s.strip() for s in args.ids.split(",") if s.strip()]
    else:
        ids = DEFAULT_IDS

    return run(ids, path)


if __name__ == "__main__":
    raise SystemExit(main())
