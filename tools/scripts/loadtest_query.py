"""小幅压测：对 /api/query 分档施压，拿延迟基线与错误率。

与 `smoke_questions.py` 的分工：那个测"答得对不对"，这个测"扛不扛得住"。
每次请求都真实调用大模型，所以默认总量很小（三档各 6 题），跑之前先想清楚成本。

指标口径：
- `wall_ms`  客户端墙钟，含网络与排队 —— 用户真实感受到的延迟
- `latency_ms` 服务端自报，只含链路内部耗时 —— 两者差值即排队成本
- 吞吐按"完成数 / 该档总耗时"算，不用 1/平均延迟（并发下那种算法会骗人）

用法：
    python tools/scripts/loadtest_query.py                      # 默认 1,3,6 各 6 题
    python tools/scripts/loadtest_query.py --concurrency 1,2,3 --n 4
    python tools/scripts/loadtest_query.py --base-url http://127.0.0.1:5060
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

OUT_DIR = ROOT / "output" / "loadtest"


def default_questions() -> Path:
    """按当前业务库名挑题库：`data/**/questions*.json` 里 `db` 字段等于执行库的那份。

    题库是**跟着库走**的资产（同一道题在财务库与电商库上答案完全不同），
    所以不能写死某个业务域的路径 —— 换库后拿错题库，测到的是"信息不足"而不是生成链路。
    找不到就报错让人显式 `--questions`，不静默退回别的库的题。
    """
    from config.settings import settings

    db = settings.business_db_name
    for path in sorted(ROOT.glob("data/**/questions*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if str(payload.get("db") or "") == db:
            return path
    raise SystemExit(
        f"没有找到 `db={db}` 的题库（data/**/questions*.json）。"
        "用 --questions 指定，或先为该库准备一份题库。"
    )


def pct(values: list[float], p: float) -> float:
    """线性插值分位数；空列表返回 0。"""
    if not values:
        return 0.0
    ordered = sorted(values)
    pos = (len(ordered) - 1) * p
    low, high = int(pos), min(int(pos) + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (pos - low)


async def one_request(
    client: httpx.AsyncClient, url: str, qid: str, question: str
) -> dict[str, Any]:
    """发一题，无论成败都返回一条记录 —— 失败也是压测数据。"""
    started = time.perf_counter()
    rec: dict[str, Any] = {"qid": qid, "question": question}
    try:
        resp = await client.post(
            url, json={"question": question, "include_detail": False, "use_vector": True}
        )
        rec["wall_ms"] = round((time.perf_counter() - started) * 1000, 1)
        rec["status"] = resp.status_code
        if resp.status_code == 200:
            body = resp.json()
            rec.update(
                latency_ms=body.get("latency_ms"),
                exec_ok=bool(body.get("exec_ok")),
                path=body.get("path"),
                rows=body.get("row_count"),
                repairs=body.get("repair_count") or 0,
                token_in=body.get("token_in") or 0,
                token_out=body.get("token_out") or 0,
                insufficient=bool(body.get("insufficient")),
                error=body.get("error_message"),
            )
        else:
            rec.update(exec_ok=False, error=resp.text[:300])
    except Exception as exc:  # noqa: BLE001 —— 超时/断连都要留下来
        rec["wall_ms"] = round((time.perf_counter() - started) * 1000, 1)
        rec.update(status=None, exec_ok=False, error=f"{type(exc).__name__}: {exc}")
    return rec


async def run_level(
    client: httpx.AsyncClient,
    url: str,
    level: int,
    pool: list[dict[str, str]],
    n: int,
    offset: int,
) -> tuple[list[dict[str, Any]], float]:
    """一档：同时投放 n 个任务，用 Semaphore 把在飞请求压在 level。"""
    sem = asyncio.Semaphore(level)

    async def guarded(q: dict[str, str]) -> dict[str, Any]:
        async with sem:
            return await one_request(client, url, q["id"], q["question"])

    picked = [pool[(offset + i) % len(pool)] for i in range(n)]
    started = time.perf_counter()
    records = await asyncio.gather(*(guarded(q) for q in picked))
    elapsed = time.perf_counter() - started

    for rec in records:
        rec["level"] = level
        rec["level_elapsed_ms"] = round(elapsed * 1000, 1)
    return records, elapsed


def report(level: int, records: list[dict[str, Any]], elapsed: float) -> None:
    ok200 = [r for r in records if r.get("status") == 200]
    good = [r for r in ok200 if r.get("exec_ok")]
    walls = [r["wall_ms"] for r in records if r.get("wall_ms")]
    inner = [float(r["latency_ms"]) for r in ok200 if r.get("latency_ms") is not None]
    tokens = sum(r.get("token_in", 0) + r.get("token_out", 0) for r in ok200)
    paths: dict[str, int] = {}
    for r in ok200:
        paths[r.get("path") or "?"] = paths.get(r.get("path") or "?", 0) + 1
    repairs = sum(r.get("repairs", 0) for r in ok200)

    print(f"[并发 {level}] {len(records)} 题，耗时 {elapsed:.1f}s")
    print(
        f"  HTTP 200: {len(ok200)}/{len(records)} | 执行成功: {len(good)}/{len(records)}"
        f" | 吞吐 {len(good) / elapsed:.2f} req/s"
    )
    print(
        f"  墙钟 ms  : P50 {pct(walls, 0.5):.0f}  P90 {pct(walls, 0.9):.0f}"
        f"  P95 {pct(walls, 0.95):.0f}  max {max(walls) if walls else 0:.0f}"
    )
    if inner:
        print(
            f"  后端 ms  : P50 {pct(inner, 0.5):.0f}  P95 {pct(inner, 0.95):.0f}"
            f"  max {max(inner):.0f}"
        )
    print(f"  token 合计 {tokens} | path {paths or '-'} | 修复合计 {repairs}")
    bad = [r for r in records if r.get("status") != 200 or not r.get("exec_ok")]
    for r in bad:
        print(f"  ✗ {r['qid']} status={r.get('status')} {str(r.get('error'))[:120]}")
    slow = [r for r in records if r.get("wall_ms", 0) > 60000]
    if slow:
        print(f"  ⚠ 超过 60s 的请求 {len(slow)} 条（疑似 LLM 重试退避）："
              + "、".join(f"{r['qid']}={r['wall_ms'] / 1000:.0f}s" for r in slow))
    print()


async def main_async(args: argparse.Namespace) -> int:
    questions_path = Path(args.questions) if args.questions else default_questions()
    pool = json.loads(questions_path.read_text(encoding="utf-8"))["questions"]
    levels = [int(x) for x in args.concurrency.split(",") if x.strip()]
    url = f"{args.base_url.rstrip('/')}/api/query"
    timeout = httpx.Timeout(args.timeout, connect=10.0)
    print(f"题库 {questions_path.name}，{len(pool)} 题")

    async with httpx.AsyncClient(timeout=timeout) as client:
        print(f"预热 1 题（吸收索引冷启动，不计入统计）…")
        warm = await one_request(client, url, pool[0]["id"], pool[0]["question"])
        print(f"  预热 {warm.get('status')} {warm.get('wall_ms', 0):.0f}ms"
              f" path={warm.get('path')} err={str(warm.get('error'))[:100]}")
        if warm.get("status") != 200:
            print("预热失败，服务不可用，压测终止。")
            return 1

        all_records: list[dict[str, Any]] = []
        offset = 1
        for level in levels:
            records, elapsed = await run_level(client, url, level, pool, args.n, offset)
            offset += args.n
            report(level, records, elapsed)
            all_records.extend(records)
            sys.stdout.flush()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    out = OUT_DIR / f"{stamp}.json"
    payload = {
        "started_at": stamp,
        "base_url": args.base_url,
        "n_per_level": args.n,
        "levels": levels,
        "warmup": warm,
        "records": all_records,
    }
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"明细已写入 {out.relative_to(ROOT)}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="小幅压测 /api/query")
    ap.add_argument("--base-url", default="http://127.0.0.1:5055")
    ap.add_argument(
        "--questions", default=None,
        help="题库 JSON 路径；默认按当前 MYSQL_DATABASE 自动匹配",
    )
    ap.add_argument("--concurrency", default="1,3,6", help="逗号分隔的并发档位")
    ap.add_argument("--n", type=int, default=6, help="每档题数")
    ap.add_argument("--timeout", type=float, default=300.0, help="单请求读取超时（秒）")
    args = ap.parse_args()

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    return asyncio.run(main_async(args))


if __name__ == "__main__":
    raise SystemExit(main())
