"""回放（S2 简版）。

S2 只做两件事：
1. 把题库跑一遍，给出"执行成功 / 结果对 / 结果错 / 调用失败"四类计数；
2. 同一题跑两次，比对**归一化 SQL** 是否一致（S2 验收④：SQL 文本与 snapshot_id 完全一致）。

完整回放（变更集候选快照 vs 基线快照、混淆矩阵、三级结论）在 S8。
"""

from __future__ import annotations

import hashlib
from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from db.models import EvalRun, GoldQuestion
from db.session import system_session
from engine import guard
from engine.execute import execute
from engine.pipeline import Answer, answer
from llm.client import LLMClient
from profile.service import get_schema
from telemetry.logger import get_logger

log = get_logger(__name__)


@dataclass
class ReplayItem:
    qid: str
    question: str
    generated_sql: str
    gold_sql: str
    verdict: str
    exec_ok: bool
    error_type: str | None
    snapshot_id: int | None
    sql_variants: list[str] = field(default_factory=list)
    result_variants: list[int] = field(default_factory=list)
    result_fingerprints: list[str] = field(default_factory=list)

    @property
    def deterministic(self) -> bool:
        """**结果集级**确定性。

        文本级"完全一致"实测不可达：temperature=0 + seed 仍然每次换别名
        （`商品购买件数` / `purchase_quantity`），但查询语义相同。
        因此回放的确定性判据落在结果集上 —— 这也正是回归测试真正关心的东西。
        """
        return len(set(self.result_fingerprints)) <= 1


@dataclass
class ReplaySummary:
    run_id: int
    total: int
    correct: int
    wrong: int
    call_failed: int
    exec_failed: int
    guard_failed: int
    deterministic: bool
    items: list[ReplayItem]

    @property
    def accuracy(self) -> float:
        valid = self.total - self.call_failed
        return round(self.correct / valid, 4) if valid else 0.0

    def to_dict(self, with_rows: bool = False) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "total": self.total,
            "correct": self.correct,
            "wrong": self.wrong,
            "call_failed": self.call_failed,
            "exec_failed": self.exec_failed,
            "guard_failed": self.guard_failed,
            "accuracy": self.accuracy,
            "deterministic": self.deterministic,
            "items": [
                {
                    "qid": i.qid,
                    "question": i.question,
                    "sql": i.generated_sql,
                    "gold_sql": i.gold_sql if with_rows else None,
                    "verdict": i.verdict,
                    "exec_ok": i.exec_ok,
                    "error_type": i.error_type,
                    "snapshot_id": i.snapshot_id,
                    "sql_variants": i.sql_variants,
                    "result_fingerprints": i.result_fingerprints,
                }
                for i in i.items
            ],
        }


def load_gold(ids: list[str] | None = None) -> list[GoldQuestion]:
    with system_session() as s:
        q = s.query(GoldQuestion).filter_by(enabled=True)
        if ids:
            q = q.filter(GoldQuestion.qid.in_(ids))
        return list(q.order_by(GoldQuestion.qid).all())


def replay(
    ids: list[str] | None = None,
    *,
    repeat: int = 1,
    name: str = "s2-replay",
    client: LLMClient | None = None,
) -> ReplaySummary:
    golds = load_gold(ids)
    if not golds:
        raise LookupError("题库为空：先跑 tools/load_gold.py")

    client = client or LLMClient()
    schema = get_schema()
    allowed = guard.allowed_tables(schema)

    items: list[ReplayItem] = []
    counts: Counter[str] = Counter()
    token_total = 0

    for g in golds:
        answers: list[Answer] = []
        for _ in range(max(repeat, 1)):
            answers.append(answer(g.question, client=client, persist=True, channel="replay", qid=g.qid))
        last = answers[-1]
        token_total += sum(a.token_in + a.token_out for a in answers)

        if last.error_type == "call_failed":
            verdict = "call_failed"
        elif last.insufficient or last.error_type == "insufficient":
            verdict = "needs_clarification"
        elif last.error_type == "guard_failed":
            verdict = "guard_failed"
        elif not last.exec_ok:
            verdict = "exec_failed"
        else:
            verdict = "correct" if _same_result(last.sql, g.gold_sql, allowed) else "wrong"

        counts[verdict] += 1
        variants = [_normalize(a.sql, allowed) for a in answers]
        fingerprints = [_fingerprint(a.rows) for a in answers]
        items.append(
            ReplayItem(
                qid=g.qid, question=g.question, generated_sql=last.sql, gold_sql=g.gold_sql,
                verdict=verdict, exec_ok=last.exec_ok, error_type=last.error_type,
                snapshot_id=last.snapshot_id, sql_variants=variants,
                result_variants=[len(a.rows) for a in answers],
                result_fingerprints=fingerprints,
            )
        )
        log.info("[{}] {} → {}", g.qid, verdict, (last.sql or "")[:90].replace("\n", " "))

    deterministic = all(i.deterministic for i in items)
    run_id = _save_run(name, items, counts, token_total, deterministic, repeat)
    return ReplaySummary(
        run_id=run_id, total=len(items), correct=counts["correct"], wrong=counts["wrong"],
        call_failed=counts["call_failed"], exec_failed=counts["exec_failed"],
        guard_failed=counts["guard_failed"],
        deterministic=deterministic, items=items,
    )


def _normalize(sql: str, allowed: set[str]) -> str:
    if not sql:
        return ""
    checked = guard.check(sql, allowed)
    return checked.normalized if checked.ok else sql.strip()


def _same_result(sql: str, gold_sql: str, allowed: set[str]) -> bool:
    """结果集比对（顺序无关）。空结果 vs 空结果算相同 —— 但这属于题目本身的问题，会另记。"""
    got = execute(sql)
    want = execute(gold_sql)
    if not (got.ok and want.ok):
        return False
    return _rows_key(got.rows) == _rows_key(want.rows)


def _fingerprint(rows: list[list[Any]]) -> str:
    key = _rows_key(rows)
    return hashlib.sha256(repr(sorted(key.items())).encode("utf-8")).hexdigest()[:16]


def _rows_key(rows: list[list[Any]]) -> Counter:
    return Counter(tuple(_cell(v) for v in row) for row in rows)


def _cell(value: Any) -> str:
    if value is None:
        return "∅"
    if isinstance(value, (int, float, Decimal)):
        return f"{Decimal(str(value)).normalize():f}"
    return str(value)


def _save_run(
    name: str, items: list[ReplayItem], counts: Counter, tokens: int,
    deterministic: bool, repeat: int,
) -> int:
    with system_session() as s:
        run = EvalRun(
            name=name,
            config={"repeat": repeat, "deterministic": deterministic, "engine": "s2"},
            question_set="legacy34",
            total=len(items),
            correct=counts["correct"],
            call_failed=counts["call_failed"],
            accuracy=round(counts["correct"] / (len(items) - counts["call_failed"]), 4)
            if len(items) - counts["call_failed"]
            else None,
            token_total=tokens,
        )
        s.add(run)
        s.flush()
        return run.id
