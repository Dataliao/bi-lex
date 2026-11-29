"""纵切主链路：归一化 → 召回 → (确定性命中 | 生成) → 守卫 → 执行 → 修复。

S7 让这条链路具备"能管住"的四件事：
1. **双路径**（D9）：命中已确认 SQL 直接执行，不调模型；未命中才生成。
2. **可修复**：分五类处理错误，语法/列不存在带反馈重试（上限 `max_repair_attempts`），
   空结果走白名单换值，超时/无权限直接降级。
3. **全留痕**：`query_trace` 记结果与修复动作（`repairs` JSON），`persist=False` 时不留（测试用）。
4. **不静默**：执行失败必须带 `error_type`，绝不返回空结果假装成功（C7）。

deterministic 只认**完全一致**的问题指纹，差一个字就回到生成路径 —— 宁可多花一次调用，
也不要拿"差不多的问题"的 SQL 去回答。
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from config.settings import settings
from engine import deterministic, guard, repair
from engine.context import DictionaryContext, retrieve
from engine.execute import ExecResult, execute
from engine.generate import SYSTEM_PROMPT, Generation, generate
from engine.normalize import (
    extract_time_range,
    normalize_question,
    question_hash,
    unit_hints,
)
from engine.trace import write_trace
from lexicon.store import SnapshotBundle, load_snapshot
from llm.client import LLMClient
from profile.service import get_schema
from telemetry.logger import get_logger

log = get_logger(__name__)

PATH_GENERATED = "generated"
PATH_DETERMINISTIC = "deterministic"


def new_trace_id() -> str:
    """请求级关联 id：日志、响应体、`query_trace.trace_id` 三处共用同一个值。"""
    return str(uuid.uuid4())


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
    path: str = PATH_GENERATED
    insufficient: bool = False
    normalized_hash: str = ""
    prompt_chars: int = 0
    # 最后一次真实发给模型的分块（修复重试时是重试那一轮的内容）。
    # 只给测试台展示用，不进 `to_dict()` —— /api/query 的调用方不需要这 5k 字符。
    prompt_blocks: list[dict[str, str]] = field(default_factory=list)
    repairs: list[dict[str, Any]] = field(default_factory=list)
    # 链路中间结果（召回明细 / Prompt 原文 / 守卫判定）。只在调用方要的时候填，
    # 默认空 —— `/api/query` 的普通调用方不需要这 5k 字符。
    detail: dict[str, Any] = field(default_factory=dict)
    channel: str = "api"
    qid: str | None = None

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
            "repairs": self.repairs,
            "path": self.path,
            "insufficient": self.insufficient,
            "normalized_hash": self.normalized_hash,
            "prompt_chars": self.prompt_chars,
            "channel": self.channel,
            "qid": self.qid,
            **({"detail": self.detail} if self.detail else {}),
        }


def answer(
    question: str,
    *,
    client: LLMClient | None = None,
    lex_snapshot_id: int | None = None,
    schema_id: int | None = None,
    persist: bool = True,
    bundle: SnapshotBundle | None = None,
    channel: str = "api",
    qid: str | None = None,
    include_detail: bool = False,
    use_vector: bool = True,
) -> Answer:
    """`bundle` 是给 S8 回放留的口子：直接喂一个 overlay 视图（D6），不碰 `lex_pointer`。

    其它调用方一律不传 —— 在线的知识来源只能是"指针指向的那个快照"。

    `include_detail=True` 额外返回链路中间结果（召回明细 / Prompt 原文 / 守卫判定），
    只给测试台用。默认关闭：那 5k 字符对 `/api/query` 的普通调用方是纯负担。

    `channel` / `qid` 只影响**留痕**，不影响任何生成行为：它们是给"事后看痕迹"用的。
    默认 `api` 是刻意的——新增调用方忘了传时，宁可被当成用户提问，也不要污染成未知。
    """
    started = time.perf_counter()
    trace_id = new_trace_id()

    schema = get_schema(schema_id)
    bundle = bundle if bundle is not None else load_snapshot(lex_snapshot_id)
    ctx = retrieve(question, bundle, use_vector=use_vector)
    time_range = extract_time_range(question)

    state = _State(
        trace_id=trace_id, question=question, schema=schema, bundle=bundle, ctx=ctx,
        schema_id=schema_id, channel=channel, qid=qid,
    )

    fixed = deterministic.lookup(question, bundle, time_range=time_range)
    if fixed is not None:
        state.path = PATH_DETERMINISTIC
        result = _run_sql(fixed.sql, schema)
        if result.ok:
            state.result = result
            state.sql = fixed.sql
            return _finish(state, started, persist, include_detail=include_detail)
        # 已确认 SQL 也会因为库结构变更而失效 —— 落痕后回落到生成路径
        _record(
            state, attempt=0, error_type=result.error_type or "other",
            action="fallback_generated", before_sql=fixed.sql, after_sql=None,
            whitelist_hit=False,
            detail={"reason": "确定性 SQL 执行失败，回落生成", "metric": fixed.metric_name},
        )
        state.path = PATH_GENERATED

    client = client or LLMClient()
    state.result = ExecResult(ok=False, error_type="call_failed")
    _generate_with_repair(state, client)

    return _finish(state, started, persist, include_detail=include_detail)


@dataclass
class _State:
    trace_id: str
    question: str
    schema: dict[str, Any]
    bundle: SnapshotBundle | None
    ctx: DictionaryContext
    schema_id: int | None
    sql: str = ""
    result: ExecResult = field(default_factory=lambda: ExecResult(ok=False, error_type="call_failed"))
    path: str = PATH_GENERATED
    insufficient: bool = False
    error_type: str | None = None
    token_in: int = 0
    token_out: int = 0
    prompt_chars: int = 0
    prompt_blocks: list[dict[str, str]] = field(default_factory=list)
    repair_count: int = 0
    repairs: list[dict[str, Any]] = field(default_factory=list)
    guard: dict[str, Any] = field(default_factory=lambda: {"ok": True, "error": None})
    channel: str = "api"
    qid: str | None = None


def _detail(state: _State) -> dict[str, Any]:
    """把链路中间结果摊开给测试台。**纯读**：不调模型、不写库、不改任何状态。

    只放"后端确实有的东西"。宁可少一块面板，也不在前端凭字段重拼一个看起来更丰满的视图 ——
    那类视图最容易在改了链路之后继续显示旧结论。
    """
    ctx = state.ctx

    def _bucket(items: list[dict[str, Any]], etype: str) -> list[dict[str, Any]]:
        return [
            {
                "entity_id": it.get("id"),
                "name": it.get("name", ""),
                "entity_type": etype,
                "score": float(it.get("_score") or 0.0),
                "table": it.get("table"),
                "column": it.get("column"),
                "business_name": it.get("business_name"),
            }
            for it in items
        ]

    time_range = extract_time_range(state.question)
    blocks = [
        {
            "label": str(b.get("label") or ""),
            "chars": len(str(b.get("content") or "")),
            "content": str(b.get("content") or ""),
        }
        for b in state.prompt_blocks
    ]

    return {
        "normalize": {
            "hash": question_hash(state.question),
            "time_range": (
                {"label": time_range.label, "readable": time_range.readable()}
                if time_range
                else None
            ),
            "unit_hints": list(unit_hints(state.question)),
        },
        "recall": {
            "vector_used": ctx.vector_used,
            "vector_note": ctx.vector_note,
            "hit_count": len(ctx.terms) + len(ctx.values) + len(ctx.relations),
            "counts": {
                "terms": len(ctx.terms),
                "values": len(ctx.values),
                "relations": len(ctx.relations),
            },
            "hits": (
                _bucket(ctx.terms, "term")
                + _bucket(ctx.values, "value")
                + _bucket(ctx.relations, "relation")
            ),
            "candidates": [dict(c) for c in ctx.candidates],
        },
        "prompt": {
            "total_chars": state.prompt_chars,
            "system_chars": len(SYSTEM_PROMPT),
            "system_text": SYSTEM_PROMPT,
            "blocks": blocks,
        },
        "guard": dict(state.guard),
    }


def _generate_with_repair(state: _State, client: LLMClient) -> None:
    history: list[str] = []
    attempt = 0

    while True:
        try:
            gen = generate(state.question, state.schema, state.ctx, client, history=history)
        except Exception as exc:  # noqa: BLE001 调用失败要如实分类，不能当"答错"（C9）
            log.error("生成失败：{}", exc)
            state.error_type = "call_failed"
            state.result = ExecResult(
                ok=False, error_type="call_failed", error_message=str(exc)[:800]
            )
            return

        state.prompt_chars = gen.prompt_chars
        state.prompt_blocks = gen.blocks
        if gen.llm:
            state.token_in += gen.llm.token_in
            state.token_out += gen.llm.token_out

        if gen.insufficient:
            state.sql = ""
            state.insufficient = True
            state.error_type = "insufficient"
            state.result = ExecResult(
                ok=False, error_type="insufficient",
                error_message="信息不足，需要澄清：" + gen.raw_text[:200],
            )
            _record(
                state, attempt=attempt, error_type="insufficient", action="clarify",
                before_sql=None, after_sql=None, whitelist_hit=False,
                detail={"raw": gen.raw_text[:400]},
            )
            return

        checked = guard.check(gen.sql, guard.allowed_tables(state.schema))
        state.guard = {"ok": checked.ok, "error": checked.error}
        if not checked.ok:
            state.sql = gen.sql
            blocking = _is_safety_block(checked.error or "")
            state.error_type = "guard_failed"
            state.result = ExecResult(ok=False, error_type="guard_failed", error_message=checked.error)
            _record(
                state, attempt=attempt, error_type="guard_failed",
                action="blocked" if blocking else "rejected",
                before_sql=gen.sql, after_sql=None, whitelist_hit=False,
                detail={"error": checked.error},
            )
            # 安全类拦截（写操作/越权表）绝不重试；格式类问题（双引号排序、解析失败）可以给一次反馈
            if blocking or attempt >= settings.max_repair_attempts:
                return
            attempt += 1
            state.repair_count += 1
            history = [f"上一轮 SQL 未通过校验：{checked.error}", "请修正后重新输出完整 SQL。"]
            continue

        state.sql = checked.sql
        result = execute(checked.sql)

        if result.ok and result.error_type != "empty_result":
            state.result = result
            return

        decision = repair.decide(
            state.question, checked.sql, result, attempt, ctx=state.ctx
        )
        state.result = result
        state.error_type = result.error_type

        if decision.action == "value_swap":
            swapped = repair.swap_values(
                checked.sql, bundle=state.bundle, ctx=state.ctx, schema=state.schema
            )
            if swapped.changed:
                checked2 = guard.check(swapped.sql, guard.allowed_tables(state.schema))
                if checked2.ok:
                    state.sql = checked2.sql
                    result2 = execute(checked2.sql)
                    state.repair_count += 1
                    _record(
                        state, attempt=attempt + 1, error_type=result.error_type or "empty_result",
                        action="value_swap", before_sql=checked.sql, after_sql=checked2.sql,
                        whitelist_hit=True,
                        detail={"changes": [c.to_dict() for c in swapped.changes]},
                    )
                    if result2.ok and result2.error_type != "empty_result":
                        state.result = result2
                        state.error_type = result2.error_type
                        return
                    result = result2
                    state.result = result2
                    state.error_type = result2.error_type
                else:
                    _record(
                        state, attempt=attempt + 1, error_type="guard_failed",
                        action="swap_rejected", before_sql=checked.sql,
                        after_sql=swapped.sql, whitelist_hit=True,
                        detail={"error": checked2.error},
                    )
            else:
                _record(
                    state, attempt=attempt, error_type=result.error_type or "empty_result",
                    action="no_swap", before_sql=checked.sql, after_sql=None,
                    whitelist_hit=False,
                    detail={"reason": "无白名单可换的值", "candidates": state.ctx.candidates},
                )
            # 换值不重生成：换完还是空，就是真的空
            return

        if decision.should_retry:
            attempt += 1
            state.repair_count += 1
            _record(
                state, attempt=attempt, error_type=result.error_type or "other",
                action="retry", before_sql=checked.sql, after_sql=None,
                whitelist_hit=False, detail={"feedback": decision.feedback},
            )
            history = decision.feedback
            continue

        _record(
            state, attempt=attempt, error_type=result.error_type or "other",
            action="degrade", before_sql=checked.sql, after_sql=None,
            whitelist_hit=False, detail={"reason": decision.note},
        )
        return


def _is_safety_block(error: str) -> bool:
    """安全类拦截：写操作、越权表、禁用函数。这类错误重试只会浪费调用，而且不该被"修正"。"""
    for marker in ("只允许 SELECT", "禁用关键字", "未授权的表", "必须且只能是", "禁止库名限定"):
        if marker in error:
            return True
    return False


def _run_sql(sql: str, schema: dict[str, Any]) -> ExecResult:
    checked = guard.check(sql, guard.allowed_tables(schema))
    if not checked.ok:
        return ExecResult(ok=False, error_type="guard_failed", error_message=checked.error)
    return execute(checked.sql)


def _record(
    state: _State,
    *,
    attempt: int,
    error_type: str,
    action: str,
    before_sql: str | None,
    after_sql: str | None,
    whitelist_hit: bool,
    detail: dict[str, Any] | None = None,
) -> None:
    state.repairs.append(
        {
            "attempt": attempt, "error_type": error_type, "action": action,
            "whitelist_hit": whitelist_hit, "detail": detail or {},
        }
    )


def _finish(state: _State, started: float, persist: bool, *, include_detail: bool = False) -> Answer:
    latency = int((time.perf_counter() - started) * 1000)
    hits = [it["name"] for it in state.ctx.terms + state.ctx.values]
    ans = Answer(
        trace_id=state.trace_id,
        question=state.question,
        sql=state.sql,
        columns=state.result.columns,
        rows=state.result.rows,
        exec_ok=state.result.ok,
        error_type=state.error_type or state.result.error_type,
        error_message=state.result.error_message,
        latency_ms=latency,
        token_in=state.token_in,
        token_out=state.token_out,
        snapshot_id=state.ctx.snapshot_id,
        schema_id=state.schema_id,
        hits=hits,
        hit_entity_ids=[it["id"] for it in state.ctx.terms + state.ctx.values],
        repair_count=state.repair_count,
        path=state.path,
        insufficient=state.insufficient,
        normalized_hash=question_hash(state.question),
        prompt_chars=state.prompt_chars,
        prompt_blocks=state.prompt_blocks,
        repairs=state.repairs,
        channel=state.channel,
        qid=state.qid,
    )
    if include_detail:
        ans.detail = _detail(state)
    if persist:
        # 旁路写入：失败只告警，不影响已经算好的回答（详见 engine/trace.py）
        write_trace(ans)
    return ans


__all__ = ["Answer", "answer", "normalize_question", "question_hash"]
