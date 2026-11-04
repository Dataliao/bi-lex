"""纵切主链路：问题 → 召回 → 生成 → 守卫 → 执行 → 留痕。

S2 只求"通"，不求"准"：
- 修复是桩（`engine/repair.py`）
- 写回是桩（`engine/writeback.py`）
- 双路径只实现 generated，deterministic 留到 S7

但 trace 从第一天就必须完整 —— 少了 trace，后面所有演化都是无源之水。
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from engine import guard, repair, writeback
from engine.context import DictionaryContext, retrieve
from engine.execute import ExecResult, execute
from engine.generate import Generation, generate
from engine.trace import new_trace_id, write_trace
from lexicon.store import load_snapshot
from llm.client import LLMClient
from profile.service import get_schema
from telemetry.logger import get_logger

log = get_logger(__name__)


@dataclass
class Answer:
    trace_id: str
    question: str
    sql: str
    columns: list[str] = field(default_factory=list)
    rows: list[list[Any]] = field(default_factory=list)
    exec_ok: bool = False
    error_type: str | None = None
    error_message: str | None = None
    latency_ms: int = 0
    token_in: int = 0
    token_out: int = 0
    snapshot_id: int | None = None
    schema_id: int | None = None
    hits: list[str] = field(default_factory=list)
    hit_entity_ids: list[int] = field(default_factory=list)
    repair_count: int = 0
    path: str = "generated"
    insufficient: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "trace_id": self.trace_id,
            "question": self.question,
            "sql": self.sql,
            "columns": self.columns,
            "rows": self.rows,
            "row_count": len(self.rows),
            "exec_ok": self.exec_ok,
            "error_type": self.error_type,
            "error_message": self.error_message,
            "latency_ms": self.latency_ms,
            "token_in": self.token_in,
            "token_out": self.token_out,
            "snapshot_id": self.snapshot_id,
            "schema_id": self.schema_id,
            "hits": self.hits,
            "repair_count": self.repair_count,
            "path": self.path,
            "insufficient": self.insufficient,
        }


def answer(
    question: str,
    *,
    client: LLMClient | None = None,
    lex_snapshot_id: int | None = None,
    schema_id: int | None = None,
    persist: bool = True,
) -> Answer:
    started = time.perf_counter()
    trace_id = new_trace_id()

    schema = get_schema(schema_id)
    bundle = load_snapshot(lex_snapshot_id)
    ctx = retrieve(question, bundle)
    client = client or LLMClient()

    gen: Generation | None = None
    result = ExecResult(ok=False, error_type="guard_failed")
    repair_count = 0

    try:
        gen = generate(question, schema, ctx, client)
    except Exception as exc:  # noqa: BLE001 调用失败要如实分类，不能当"答错"（C9）
        latency = int((time.perf_counter() - started) * 1000)
        log.error("生成失败：{}", exc)
        ans = Answer(
            trace_id=trace_id, question=question, sql="", exec_ok=False,
            error_type="call_failed", error_message=str(exc)[:800], latency_ms=latency,
            snapshot_id=ctx.snapshot_id, schema_id=schema_id,
            hits=[it["name"] for it in ctx.terms + ctx.values],
            hit_entity_ids=[it["id"] for it in ctx.terms + ctx.values],
        )
        if persist:
            _persist(ans)
        return ans

    answer_sql = gen.sql
    if not gen.insufficient:
        checked = guard.check(gen.sql, guard.allowed_tables(schema))
        if not checked.ok:
            result = ExecResult(ok=False, error_type="guard_failed", error_message=checked.error)
            answer_sql = gen.sql
        else:
            answer_sql = checked.sql
            result = execute(checked.sql)
            decision = repair.decide(question, checked.sql, result, attempt=0)
            if decision.should_retry:  # S2 桩恒为 False，接口先定住
                repair_count += 1

    latency = int((time.perf_counter() - started) * 1000)
    ans = Answer(
        trace_id=trace_id,
        question=question,
        sql=answer_sql,
        columns=result.columns,
        rows=result.rows,
        exec_ok=result.ok,
        error_type=result.error_type,
        error_message=result.error_message,
        latency_ms=latency,
        token_in=gen.llm.token_in if gen.llm else 0,
        token_out=gen.llm.token_out if gen.llm else 0,
        snapshot_id=ctx.snapshot_id,
        schema_id=schema_id,
        hits=[it["name"] for it in ctx.terms + ctx.values],
        hit_entity_ids=[it["id"] for it in ctx.terms + ctx.values],
        repair_count=repair_count,
        insufficient=gen.insufficient,
    )
    if persist:
        _persist(ans)
    writeback.propose(question, trace_id, {"exec_ok": ans.exec_ok, "error_type": ans.error_type})
    return ans


def _persist(ans: Answer) -> None:
    write_trace(
        trace_id=ans.trace_id,
        question=ans.question,
        path=ans.path,
        snapshot_id=ans.snapshot_id,
        sql_text=ans.sql or None,
        exec_ok=ans.exec_ok,
        error_type=ans.error_type,
        row_count=len(ans.rows),
        latency_ms=ans.latency_ms,
        token_in=ans.token_in,
        token_out=ans.token_out,
        hit_entity_ids=ans.hit_entity_ids or None,
        repair_count=ans.repair_count,
    )
