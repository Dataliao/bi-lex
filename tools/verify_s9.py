"""S9 自检：时效降权、审计可解释、审计只读。

三条验收里有两件必须"真跑一遍"才信：
- 降权后**还能被召回**（只降不下架这件事，光看代码不算数）；
- 审计真的能回答"当时用了哪一版"（版本号是回查出来的，不是拍脑袋）。

降权检查用**内存合成快照**做：把某条知识的 `verified_at` 往前调 200 天、状态置 stale，
重建索引后比较分数。不改库、不留副作用，但走的是与线上完全相同的 recall 代码。
"""

from __future__ import annotations

import copy
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sqlalchemy import text  # noqa: E402
from sqlalchemy.exc import DBAPIError  # noqa: E402

from db.session import system_session  # noqa: E402
from engine.audit import trace_audit  # noqa: E402
from engine.recall import recall  # noqa: E402
from lexicon.freshness import factor  # noqa: E402
from lexicon.store import SnapshotBundle, load_snapshot  # noqa: E402

QUESTION = "江浙沪地区的订单金额合计是多少"


def _aged(base: SnapshotBundle, days: int) -> SnapshotBundle:
    """合成一份"这条知识 200 天没核过"的快照，其它条目不变。"""
    values = copy.deepcopy(base.values)
    target = next((v for v in values if v["name"] == "addresses.region=华东"), None)
    if target is None and values:
        target = values[0]
    if target is not None:
        target["verified_at"] = (date.today() - timedelta(days=days)).isoformat()
        target["status"] = "stale"
    return SnapshotBundle(
        snapshot_id=base.snapshot_id,
        entity_count=base.entity_count,
        alias_count=base.alias_count,
        content_hash=f"s9check:{days}",
        terms=copy.deepcopy(base.terms),
        values=values,
        metrics=copy.deepcopy(base.metrics),
        relations=copy.deepcopy(base.relations),
    )


def check_freshness_decay() -> bool:
    base = load_snapshot()
    if base is None:
        print("[FAIL] 没有快照")
        return False

    fresh = recall(QUESTION, base, use_vector=False)
    aged = recall(QUESTION, _aged(base, 200), use_vector=False)

    before = {h.entity_id: h.score for h in fresh.hits}
    after = {h.entity_id: h.score for h in aged.hits}

    if not before:
        print("[FAIL] 基线召回为空，无法比较")
        return False

    dropped = [eid for eid in before if eid in after and after[eid] < before[eid]]
    survived = [eid for eid in before if eid in after]

    print(
        f"[{'PASS' if dropped and len(survived) == len(before) else 'FAIL'}] "
        f"过期降权不下架：基线命中 {len(before)} 条，老化后仍有 {len(survived)} 条在池，"
        f"其中 {len(dropped)} 条权重下降"
    )
    for eid in dropped[:3]:
        print(f"        entity {eid}: {before[eid]:.3f} → {after[eid]:.3f}")

    sample = next((v for v in _aged(base, 200).values if v.get("status") == "stale"), None)
    print(f"[INFO] 老化样本的时效因子 {factor(sample):.2f}（1.0=新，0.6=过期档）")
    return bool(dropped) and len(survived) == len(before)


def check_audit_version() -> bool:
    with system_session() as s:
        row = s.execute(
            text(
                "SELECT trace_id FROM query_trace "
                "WHERE hit_entity_ids IS NOT NULL AND JSON_LENGTH(hit_entity_ids) > 0 "
                "ORDER BY id DESC LIMIT 1"
            )
        ).first()
    if row is None:
        print("[INFO] 还没有带命中条目的痕迹，跳过版本追溯（跑一次 ask 再验）")
        return True

    audit = trace_audit(row[0])
    if audit is None or not audit.hits:
        print("[FAIL] 审计拿不到命中条目")
        return False

    with_version = [h for h in audit.hits if h.get("version_no") is not None]
    ok = bool(with_version)
    print(
        f"[{'PASS' if ok else 'FAIL'}] 审计可解释：trace {row[0][:8]} 命中 {len(audit.hits)} 条，"
        f"{len(with_version)} 条能追到当时版本"
    )
    for hit in with_version[:3]:
        print(f"        {hit['name']} → v{hit['version_no']}（{hit['version_action']}）")
    return ok


def check_audit_readonly() -> bool:
    ok = True
    with system_session() as s:
        for sql, label in (
            ("UPDATE lex_audit SET actor='tamper' WHERE id=1", "UPDATE"),
            ("DELETE FROM lex_audit WHERE id=1", "DELETE"),
        ):
            try:
                s.execute(text(sql))
                s.rollback()
                print(f"[FAIL] 审计表允许 {label} —— 只读没守住")
                ok = False
            except DBAPIError as exc:
                print(f"[PASS] 审计表拒绝 {label}：{str(exc.orig)[:60]}")
                s.rollback()
    return ok


def main() -> int:
    results = [check_freshness_decay(), check_audit_version(), check_audit_readonly()]
    print("\n结论：", "全部通过" if all(results) else "有不通过项，见上")
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
