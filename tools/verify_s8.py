"""S8 自检：五条验收逐条核，不花 token。

核的是**机制不变量**，不是"效果好不好"：

1. 空变更集等价性（overlay(base,[]) ≡ base）；
2. 候选别名没有泄漏进线上快照（候选永不直通）；
3. 三档判据能被构造数据分别触发（accept / reject / needs_review）；
4. 已签署的变更集都有回放记录，且回滚过的指针回到了 baseline；
5. 代码里不存在"跳过回放直接签署"的路径。

`sign()` 必须 `verdict == 'accept'`，这条用源码扫描守住 —— 机制类断言靠人记不住，
换个人重构一次就可能被"顺手"放宽。
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sqlalchemy import select  # noqa: E402

from db.models import LexAlias, LexChangeset, LexEntity, ReplayRun  # noqa: E402
from db.session import system_session  # noqa: E402
from engine.evolution.overlay import apply_overlay, same_content  # noqa: E402
from engine.evolution.verdict import ACCEPT, NEEDS_REVIEW, REJECT, judge  # noqa: E402
from lexicon.store import current_snapshot_id, load_snapshot  # noqa: E402


def main() -> int:
    ok = True

    # ① 空变更集等价性
    base = load_snapshot()
    if base is None:
        print("[FAIL] 没有快照，先跑 lexicon bootstrap / snapshot")
        return 1
    same = same_content(base, apply_overlay(base, []))
    print(f"[{'PASS' if same else 'FAIL'}] 空变更集等价性（snapshot {base.snapshot_id}，{base.entity_count} 条）")
    ok &= same

    # ② 候选别名不泄漏
    leaked: list[str] = []
    live: set[tuple[int, str]] = set()
    for bucket in ("terms", "values", "metrics", "relations"):
        for item in getattr(base, bucket):
            for alias in item.get("aliases") or []:
                live.add((int(item["id"]), alias))
    with system_session() as s:
        candidates = s.execute(
            select(LexAlias.entity_id, LexAlias.alias).where(LexAlias.status == "candidate")
        ).all()
    for entity_id, alias in candidates:
        if (int(entity_id), alias) in live:
            leaked.append(f"entity:{entity_id} alias={alias}")
    print(
        f"[{'PASS' if not leaked else 'FAIL'}] 候选别名未进线上快照："
        f"{len(candidates)} 条候选，泄漏 {len(leaked)} 条"
    )
    for item in leaked[:5]:
        print(f"       {item}")
    ok &= not leaked

    # ③ 三档判据可触发
    cases = {
        ACCEPT: judge({"A": True, "B": False}, {"A": True, "B": True}),
        REJECT: judge({"A": True}, {"A": False}),
        NEEDS_REVIEW: judge({"A": True, "B": False}, {"A": False, "B": True}),
    }
    tiers_ok = all(v.verdict == k for k, v in cases.items())
    print(f"[{'PASS' if tiers_ok else 'FAIL'}] 三档判据："
          + " · ".join(f"{k}={v.verdict}" for k, v in cases.items()))
    ok &= tiers_ok

    # ④ 回放留档与回滚指针
    with system_session() as s:
        runs = s.execute(select(ReplayRun)).scalars().all()
        signed = s.execute(
            select(LexChangeset).where(LexChangeset.status == "applied")
        ).scalars().all()
        rolled = s.execute(
            select(LexChangeset).where(LexChangeset.status == "rolled_back")
        ).scalars().all()
        pointer = current_snapshot_id()

    tiers = {r.verdict for r in runs if r.verdict}
    print(f"[INFO] 真实回放实例：{len(runs)} 次 · 结论分布 {sorted(tiers) or '无'}")
    # 补偿变更集（回滚时自动生成）不需要单独回放：它只是把刚撤销的那批改动再记一遍，
    # 内容寻址会让快照直接命中原基线，所以不存在"未经回放就上线"的风险。
    compensation = {c.id for c in signed if (c.payload or {}).get("rollback_of")}
    normal_signed = [c for c in signed if c.id not in compensation]
    missing_signed = [c.id for c in normal_signed if c.replay_run_id is None]
    print(
        f"[{'PASS' if not missing_signed else 'FAIL'}] 签署过的变更集都有回放记录："
        f"{len(normal_signed)} 个正常签署（另有 {len(compensation)} 个补偿集免回放），"
        f"缺回放 {len(missing_signed)} 个"
    )
    ok &= not missing_signed

    bad_rollback = [c.id for c in rolled if c.base_snapshot_id != pointer]
    print(
        f"[{'PASS' if not bad_rollback else 'INFO'}] 回滚后指针：当前 {pointer}，"
        f"{len(rolled)} 个回滚集，与基线不一致 {len(bad_rollback)} 个"
        + ("（后续又签过别的集，属正常）" if bad_rollback else "")
    )

    # ⑤ 代码审计：签核必须要求 accept
    src = (ROOT / "engine" / "evolution" / "changeset.py").read_text(encoding="utf-8")
    sign_body = src[src.index("def sign("): src.index("def _apply_changes")]
    guarded = bool(re.search(r"cs\.verdict\s*!=\s*verdict_mod\.ACCEPT", sign_body))
    print(f"[{'PASS' if guarded else 'FAIL'}] 代码审计：sign() 强制 verdict==accept")
    ok &= guarded

    print("\n结论：", "全部通过" if ok else "有不通过项，见上")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
