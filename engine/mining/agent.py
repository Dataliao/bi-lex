"""挖掘 Agent：一次真实模型调用，产出候选知识。

**只调用一次**，要求模型一次返回三类（术语 / 同义词 / 口径）。
分三次调用的代价是多付两次输入 token，收益只是"单类结果更整齐"——
而这三类本来就要互相参照（"这个口径指向哪一列"必须先识别出列）。

失败语义很重要：模型不通 → 抛 `MiningError`，**绝不能返回空候选**。
"模型挂了"与"这条 SQL 挖不出知识"是两件事，混在一起会让审核员以为后者才是常态。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from engine.mining import prompt as mining_prompt
from engine.mining.schema_digest import digest
from engine.mining.validate import Candidate, apply as validate_apply
from config.settings import settings
from llm.client import LLMClient, LLMError, get_llm
from telemetry.logger import get_logger

log = get_logger(__name__)

# 挖掘的输出比生成长得多（三类知识 + business_name + 理由），
# 2048 在一张十几列的表上会截断。给一个下限，避免"回答被截断"伪装成"模型不会写"。
MINING_MAX_TOKENS = 3072


class MiningError(RuntimeError):
    """挖掘失败（模型不通 / 返回不是 JSON）。**不得**降级成"0 条候选"。"""


@dataclass
class MineOutcome:
    """一次挖掘的结果：候选 + 被挡下的 + 出处。"""

    candidates: list[Candidate] = field(default_factory=list)
    dropped: list[dict[str, str]] = field(default_factory=list)
    tables: list[str] = field(default_factory=list)
    model: str = ""
    token_in: int = 0
    token_out: int = 0
    prompt_chars: int = 0

    @property
    def counts(self) -> dict[str, int]:
        out = {"term": 0, "synonym": 0, "rule": 0}
        for cand in self.candidates:
            out[cand.kind] = out.get(cand.kind, 0) + 1
        return out


def _known_columns() -> dict[str, set[str]]:
    """从最新画像里取 {表: {列}}，给校验器判"字段是否真实存在"。"""
    from profile.service import get_schema

    schema = get_schema()
    return {
        str(t.get("name", "")).lower(): {str(c.get("name", "")).lower() for c in t.get("columns") or []}
        for t in schema.get("tables", [])
    }


def mine(
    question: str,
    sql: str,
    *,
    client: LLMClient | None = None,
) -> MineOutcome:
    """从 (问题, 正确 SQL) 里挖候选知识。抛 `MiningError` 表示模型侧失败。"""
    question = (question or "").strip()
    sql = (sql or "").strip()
    if not question or not sql:
        raise MiningError("问题与 SQL 都不能为空")

    schema_block, tables = digest(sql)
    user = mining_prompt.build_user_prompt(question, sql, schema_block)
    messages = [
        {"role": "system", "content": mining_prompt.MINING_SYSTEM},
        {"role": "user", "content": user},
    ]

    llm = client or get_llm()
    try:
        # `thinking_budget=0`：挖掘要的是一段结构化 JSON，不需要模型先想一遍。
        # 实测开着思考时，思考 token 与正文共用 max_tokens，2048 会在 JSON 中途截断
        # （报 "Unterminated string"）—— 看起来像模型不会写，其实是预算被思考吃掉了。
        payload, result = llm.chat_json(
            messages,
            thinking_budget=0,
            max_tokens=max(settings.llm_max_tokens, MINING_MAX_TOKENS),
        )
    except LLMError as exc:
        raise MiningError(f"挖掘模型调用失败：{exc}") from exc

    if not isinstance(payload, dict):
        raise MiningError(f"挖掘返回的不是 JSON 对象：{type(payload).__name__}")

    known = _known_columns()
    if tables:
        # 只训校验器认这几张表：模型提到别的表的列，一律判不存在（防"顺手补全"）
        known = {t: cols for t, cols in known.items() if t in set(tables)}

    validated = validate_apply(payload, known)
    outcome = MineOutcome(
        candidates=validated.accepted,
        dropped=validated.dropped,
        tables=tables,
        model=result.model,
        token_in=result.token_in,
        token_out=result.token_out,
        prompt_chars=len(mining_prompt.MINING_SYSTEM) + len(user),
    )
    log.info(
        "挖掘完成：候选 {}（术语 {} / 同义词 {} / 口径 {}），挡下 {} 条，涉及表 {}",
        len(outcome.candidates), outcome.counts["term"], outcome.counts["synonym"],
        outcome.counts["rule"], len(outcome.dropped), ", ".join(tables) or "—",
    )
    return outcome
