"""检索质量评估：不调生成模型，只测召回本身（S6 验收①）。

两个指标：
- **Top-3 命中率**：前 3 条命中里至少有一条落在金标准涉及的表上（"模型能不能看到对的东西"）
- **表召回**：金标准涉及的表被命中表覆盖的比例（"能看到多少"）

为什么不看准确率：准确率混了生成、修复、判定三层；检索挂了和模型答错在准确率上是同一个数字。
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import sqlglot  # noqa: E402
from sqlglot import exp  # noqa: E402

from db.models import GoldQuestion  # noqa: E402
from db.session import system_session  # noqa: E402
from engine.recall import recall  # noqa: E402


def gold_tables(sql: str) -> set[str]:
    try:
        tree = sqlglot.parse_one(sql, read="mysql")
    except Exception:  # noqa: BLE001
        return set()
    return {t.name for t in tree.find_all(exp.Table) if t.name}


def main() -> int:
    with system_session() as s:
        questions = s.query(GoldQuestion).filter_by(enabled=True).order_by(GoldQuestion.qid).all()

    top3_ok = 0
    recall_sum = 0.0
    detail: list[str] = []

    for q in questions:
        expected = gold_tables(q.gold_sql)
        r = recall(q.question)
        hit = set(r.hit_tables)
        top3 = {h.item.get("table") for h in r.hits[:3]}
        ok = bool(expected & top3)
        top3_ok += int(ok)
        coverage = len(expected & hit) / len(expected) if expected else 1.0
        recall_sum += coverage
        detail.append(
            f"{q.qid} top3={'✓' if ok else '✗'} 表召回={coverage:.2f} "
            f"期望={sorted(expected)} 命中={sorted(hit)}"
        )

    total = len(questions)
    print("=" * 70)
    print(f"题数 {total} · Top-3 命中率 {top3_ok / total:.1%} · 平均表召回 {recall_sum / total:.2f}")
    print("=" * 70)
    for line in detail:
        if "✓" not in line:
            print(line)
    return 0 if top3_ok / total >= 0.9 else 1


if __name__ == "__main__":
    raise SystemExit(main())
