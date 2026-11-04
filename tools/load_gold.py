"""把冻结的 34 题导入 `gold_question`。

数据源是 `legacy/evidence/questions/questions_v2.json`（只读，不改写）。
导入时要挡住两件事：
1. 题集内容漂移 —— 用 sha256 记进日志，与 evidence README 的指纹对照；
2. 重复导入 —— 按 (qid, source_set) 唯一键 upsert。
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from db.models import GoldQuestion
from db.session import system_session

EVIDENCE = Path(__file__).resolve().parents[1] / "legacy" / "evidence" / "questions" / "questions_v2.json"
EXPECTED_SHA_PREFIX = "f16d8c919d572d0e"


def load(path: Path = EVIDENCE) -> int:
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if not digest.startswith(EXPECTED_SHA_PREFIX):
        raise SystemExit(
            f"题集指纹不符：{digest[:16]} != {EXPECTED_SHA_PREFIX}。"
            "证据区被改动过，先查清楚再导入。"
        )

    payload = json.loads(raw.decode("utf-8"))
    questions = payload["questions"]

    with system_session() as s:
        created = updated = 0
        for q in questions:
            existing = (
                s.query(GoldQuestion)
                .filter_by(qid=q["id"], source_set="legacy34")
                .one_or_none()
            )
            fields = {
                "question": q["question"],
                "gold_sql": q["sql"],
                "expect_rows": q.get("expect_rows"),
                "dims": q.get("dims"),
                "subset": q.get("subset"),
                "equiv_min_tables": q.get("equiv_min_tables"),
                "value_alias_required": bool(q.get("value_alias_required")),
            }
            if existing is None:
                s.add(GoldQuestion(qid=q["id"], source_set="legacy34", **fields))
                created += 1
            else:
                for k, v in fields.items():
                    setattr(existing, k, v)
                updated += 1
    print(f"题集 v{payload.get('version')} / {digest[:16]} / {len(questions)} 题 → 新建 {created}，更新 {updated}")
    return len(questions)


if __name__ == "__main__":
    load()
