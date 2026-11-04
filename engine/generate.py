"""生成：Prompt 装配 + 调用大模型 + 取回 SQL。

规则 1~9 是从旧系统 25→31 题那次实测里留下来的（C2：只有指令层能消歧），
逐条对应一道或几道错题，**不要随手增删**；新增规则要先说明它修哪道题。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from engine.context import DictionaryContext, render_dictionary, render_schema
from llm.client import LLMClient, LLMResult
from telemetry.logger import get_logger

log = get_logger(__name__)

SYSTEM_PROMPT = """\
你是一名资深的 BI 数据分析师，精通 MySQL 方言的 SQL 编写。
你的任务：把用户的自然语言问题，翻译成**一条**严格可执行的 MySQL SELECT 查询。

必须遵守的规则：
1. 只输出 SQL 本身，不要任何解释、前后缀、markdown 代码围栏或中文说明。
2. 只允许 SELECT 查询，严禁 INSERT/UPDATE/DELETE/DROP/ALTER/CREATE 等任何写操作。
3. 只能使用【可用表结构】中出现过的表名与字段名，禁止臆造字段。
4. 涉及聚合统计时，字段别名使用业务可读的中文或英文别名。
5. 除非用户明确要求全部数据，否则加 LIMIT 500（执行层上限就是 500 行，写更小的值会让结果被静默截断）。
6. 若问题信息不足以生成 SQL，输出：-- INSUFFICIENT_INFO: 缺少的具体信息
7. 字段说明只说明该字段自身的含义与口径，不得据此为整条查询追加过滤条件；
   只有用户明确要求按某状态或某口径统计时才过滤。
8. 同一属性若同时存在 X 与 X_name 两列（如 member_level 与 member_level_name），
   分组与输出用 X_name；X 只用于过滤，排序也必须用 X_name，若必须按 X 排序则把 X 一并写进 GROUP BY。
9. 输出列必须与问题所问的指标一一对应，不要附加问题未要求的中间列或辅助列
   （例如只问占比时，不要同时输出分子与分母）。

MySQL 硬性约束：
- 标识符（表名/字段名/别名）一律不要加引号；确需加引号时只能用反引号 `，双引号是字符串字面量。
- 分组查询中 SELECT 列表里的非聚合列必须全部出现在 GROUP BY 中（ONLY_FULL_GROUP_BY 已开启）。
- 时间加减用 DATE_SUB() / DATE_ADD() 配 INTERVAL；取当前日期用 CURDATE()。
- 类型转换用 CAST(x AS SIGNED) / CAST(x AS DECIMAL(12,2)) / CAST(x AS CHAR)。
- 字符串拼接用 CONCAT(a, b)，不支持 || 运算符。
"""

SQL_MARKER = "-- INSUFFICIENT_INFO"
_FENCE = re.compile(r"```(?:sql)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)


@dataclass
class Generation:
    sql: str
    raw_text: str
    insufficient: bool
    llm: LLMResult | None
    prompt_chars: int


def build_messages(
    question: str, schema: dict[str, Any], ctx: DictionaryContext, history: list[str] | None = None
) -> list[dict[str, str]]:
    parts = [render_schema(schema, ctx)]
    dict_block = render_dictionary(ctx)
    if dict_block:
        parts.append(dict_block)
    if history:
        parts.append("【此前的错误反馈】\n" + "\n".join(history))
    parts.append(f"【问题】\n{question}\n\n【SQL】")
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": "\n\n".join(parts)},
    ]


def extract_sql(text: str) -> str:
    """从模型输出里抠 SQL。宁可返回空串，也不猜。"""
    raw = (text or "").strip()
    if not raw:
        return ""
    m = _FENCE.search(raw)
    if m:
        raw = m.group(1).strip()
    if SQL_MARKER in raw:
        return SQL_MARKER
    # 去掉常见的寒暄前缀
    raw = re.sub(r"^(好的|以下是|这是)[^\n]*\n+(?=(select|with)\b)", "", raw, flags=re.IGNORECASE)
    lines = [ln for ln in raw.splitlines() if not ln.strip().startswith("--")]
    return "\n".join(lines).strip().rstrip(";").strip()


def generate(
    question: str,
    schema: dict[str, Any],
    ctx: DictionaryContext,
    client: LLMClient,
    history: list[str] | None = None,
) -> Generation:
    messages = build_messages(question, schema, ctx, history)
    prompt_chars = sum(len(m["content"]) for m in messages)
    result = client.chat(messages)
    sql = extract_sql(result.text)
    insufficient = sql.startswith(SQL_MARKER)
    log.info("生成完成 chars={} tokens={} insufficient={}", prompt_chars, result.tokens, insufficient)
    return Generation(
        sql="" if insufficient else sql,
        raw_text=result.text,
        insufficient=insufficient,
        llm=result,
        prompt_chars=prompt_chars,
    )
