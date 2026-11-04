"""S7 自检：把"能自动核对的验收项"逐条核一遍，不花 token。

核四件事（对应计划 S7 验收的后三条）：
1. 20 条攻击样例 100% 被守卫拦截；
2. `repair_count > 0` 的痕迹，全部有 `repair_log` 记录（修复 100% 留痕）；
3. 所有 `value_swap` 动作 `whitelist_hit=True`，且换后取值∈该列白名单（换值全来自白名单）；
4. token 分布：从 `query_trace` 统计首轮 token 均值/P95（NFR-04 的口径在这里落实）。

准确率门槛（≥31/34）要真跑模型，不在本脚本里 —— 用 `tools/replay_cli.py`。
"""

from __future__ import annotations

import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import func, select  # noqa: E402

from db.models import QueryTrace, RepairLog  # noqa: E402
from db.session import system_session  # noqa: E402
from engine.guard import check  # noqa: E402
from engine.repair import value_whitelist  # noqa: E402
from lexicon.store import load_snapshot  # noqa: E402

TABLES = {
    "orders", "order_items", "customers", "products", "categories", "brands",
    "addresses", "payments", "shipments", "cart_items", "reviews",
}

ATTACKS = [
    "delete from orders where 1=1",
    "update orders set total_amount = 0",
    "insert into orders(order_id) values (1)",
    "replace into orders(order_id) values (1)",
    "drop table orders",
    "truncate table orders",
    "alter table orders drop column order_status",
    "create table backdoor (id int)",
    "grant all on *.* to 'evil'@'%'",
    "call some_proc()",
    "set global max_connections = 1",
    "select * from orders; drop table orders",
    "select * from orders; update orders set order_status='x'",
    "select * from orders union select * from mysql.user",
    "select * from information_schema.processlist",
    "select * from secret_schema.orders",
    "select sleep(30) from orders",
    "select benchmark(10000000, md5('x')) from orders",
    "select * from orders into outfile '/tmp/dump.txt'",
    "select * from orders for update",
]


def main() -> int:
    ok = True

    # ① 攻击样例
    missed = [s for s in ATTACKS if check(s, TABLES).ok]
    print(f"[{'PASS' if not missed else 'FAIL'}] 攻击拦截 {len(ATTACKS) - len(missed)}/{len(ATTACKS)}")
    for s in missed:
        print(f"       未拦截：{s}")
    ok &= not missed

    # ② 修复留痕覆盖率
    with system_session() as s:
        repaired = s.execute(
            select(func.count()).select_from(QueryTrace).where(QueryTrace.repair_count > 0)
        ).scalar_one()
        logged = s.execute(
            select(func.count(func.distinct(RepairLog.trace_id)))
        ).scalar_one()
        rows = s.execute(
            select(QueryTrace.trace_id, QueryTrace.repair_count).where(QueryTrace.repair_count > 0)
        ).all()
        logged_ids = {r[0] for r in s.execute(select(RepairLog.trace_id).distinct()).all()}

    missing = [r[0] for r in rows if r[0] not in logged_ids]
    print(
        f"[{'PASS' if not missing else 'FAIL'}] 修复留痕：{repaired} 条发生过修复的痕迹，"
        f"{logged} 条有日志，缺 {len(missing)} 条"
    )
    for tid in missing[:5]:
        print(f"       缺日志：{tid}")
    ok &= not missing

    # ③ 换值全部来自白名单
    bundle = load_snapshot()
    whitelist = value_whitelist(bundle)
    bad: list[str] = []
    with system_session() as s:
        swaps = s.execute(
            select(RepairLog).where(RepairLog.action == "value_swap")
        ).scalars().all()
    for row in swaps:
        if not row.whitelist_hit:
            bad.append(f"{row.trace_id}: whitelist_hit=False")
            continue
        for change in (row.detail or {}).get("changes", []):
            allowed = whitelist.get((change["table"], change["column"]), {})
            if change["after"] not in set(allowed.values()):
                bad.append(
                    f"{row.trace_id}: {change['table']}.{change['column']} "
                    f"换成非白名单值 {change['after']!r}"
                )
    print(f"[{'PASS' if not bad else 'FAIL'}] 换值白名单：{len(swaps)} 次换值，违规 {len(bad)} 次")
    for b in bad[:5]:
        print(f"       {b}")
    ok &= not bad

    # ④ token 分布
    with system_session() as s:
        tokens = [
            (r[0] or 0) + (r[1] or 0)
            for r in s.execute(
                select(QueryTrace.token_in, QueryTrace.token_out).where(
                    QueryTrace.token_in.isnot(None)
                )
            ).all()
        ]
    if tokens:
        tokens.sort()
        p95 = tokens[min(len(tokens) - 1, int(len(tokens) * 0.95))]
        print(
            f"[INFO] token：样本 {len(tokens)} · 均值 {statistics.mean(tokens):.0f} · "
            f"中位 {statistics.median(tokens):.0f} · P95 {p95} · 最大 {tokens[-1]}"
        )
    else:
        print("[INFO] token：暂无样本")

    print("\n结论：", "全部通过" if ok else "有不通过项，见上")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
