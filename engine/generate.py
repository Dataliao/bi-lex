"""生成：Prompt 装配 + 调用大模型 + 取回 SQL。

Prompt 分五层，**顺序与边界都是设计**（S7 工作项③）：

1. `SYSTEM_RULES`（系统消息）：角色 + 规则 1~9。规则来自旧系统 25→31 题那次实测，
   逐条对应一道或几道错题，**不要随手增删**；新增规则要先说明它修哪道题。
2. `DIALECT_RULES`（系统消息）：方言硬约束。方言知识只放在这里与 `DialectSpec`，
   不在业务代码里散落字面量（C10）。
3. 表结构块：只放结构与 FK 标记，不放列注释（C1）。
4. 命中知识块：字段说明 / 取值对照 / 关联关系 / 筛选口径 / 候选取值（S6）。
5. 时间基准块：今天是哪天、相对时间换算成什么绝对区间（S7 工作项①）。
6. 问题 + 错误反馈（如果有）。

few-shot 单独一组，默认空：**不允许拿 `gold_question` 当示例**，
那是评测集，放进 Prompt 等于数据泄漏，准确率会变成假数字。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from engine.context import DictionaryContext, render_dictionary, render_schema
from engine.normalize import render_time_block
from llm.client import LLMClient, LLMResult
from telemetry.logger import get_logger

log = get_logger(__name__)

SYSTEM_RULES = """\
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
8. 按实体分组时，GROUP BY 必须带上该实体的**唯一键**（主键），只写名称会把同名实体合并。
   例：按客户分组要写 GROUP BY customer_id, customer_name；按会员等级输出要用 member_level_name，
   但分组仍需带上 member_level。名称用于输出与排序，唯一键用于分组。
9. 输出列必须与问题所问的指标一一对应，不要附加问题未要求的中间列或辅助列
   （例如只问占比时，不要同时输出分子与分母）。"""

DIALECT_RULES = """\
MySQL 硬性约束：
- 标识符（表名/字段名/别名）一律不要加引号；确需加引号时只能用反引号 `，双引号是字符串字面量。
- 分组查询中 SELECT 列表里的非聚合列必须全部出现在 GROUP BY 中（ONLY_FULL_GROUP_BY 已开启）。
- 时间加减用 DATE_SUB() / DATE_ADD() 配 INTERVAL；取当前日期用 CURDATE()。
- 类型转换用 CAST(x AS SIGNED) / CAST(x AS DECIMAL(12,2)) / CAST(x AS CHAR)。
- 字符串拼接用 CONCAT(a, b)，不支持 || 运算符。"""

# 输出规范：**不是业务规则**，是"结果长什么样"的约定。
# 单独成块的理由：SYSTEM_RULES 锁定 9 条业务规则（有测试卡条数），
# 而这条来自金标准的**统一约定**——34 题里 16 道的金标准都 `ROUND(...,2)`，
# 3 道"用百分数表示"的金标准都是裸数值。过去没写，模型只能猜，
# D03 的 AVG 一露出长小数就判错。对所有题一视同仁，不是给哪道题开后门。
OUTPUT_RULES = """\
输出规范（对结果外形的要求，不是业务规则）：
- 金额类结果保留两位小数：ROUND(表达式, 2)。计数类（COUNT）不要加 ROUND。
- 占比 / 百分比类结果输出**数值本身**，不要拼接 '%' 字符，也不要转成字符串。
  例：占比 45.04 就输出 45.04，不要输出 '45.04%'。"""

SQL_MARKER = "-- INSUFFICIENT_INFO"
_FENCE = re.compile(r"```(?:sql)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)


@dataclass
class Generation:
    sql: str
    raw_text: str
    insufficient: bool
    llm: LLMResult | None
    prompt_chars: int
    layers: dict[str, int] = field(default_factory=dict)
    # 本次**实际**送进模型的分块（含修复轮追加的错误反馈）。
    # 页面要展示"注入了什么"，就不能拿诊断侧重新拼一遍 —— 重试后那一轮的内容不一样。
    blocks: list[dict[str, str]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "sql": self.sql, "insufficient": self.insufficient,
            "prompt_chars": self.prompt_chars, "layers": self.layers,
        }


SYSTEM_PROMPT = SYSTEM_RULES + "\n\n" + DIALECT_RULES + "\n\n" + OUTPUT_RULES


def _split_dictionary(block: str) -> list[dict[str, str]]:
    """把命中知识块按 `【...】` 再切开，一块一个 label。

    切分与还原必须字节等价：`"\\n\\n".join(...)` 拼回去要和原串一模一样，
    否则"页面看到的 Prompt"与"模型收到的 Prompt"就不是同一份了。
    """
    out: list[dict[str, str]] = []
    for part in block.split("\n\n【"):
        text = part if part.startswith("【") else f"【{part}"
        label = text.split("】", 1)[0].lstrip("【")
        out.append({"label": label, "content": text})
    return out


def build_blocks(
    question: str,
    schema: dict[str, Any],
    ctx: DictionaryContext,
    history: list[str] | None = None,
    *,
    few_shot: list[tuple[str, str]] | None = None,
    today: date | None = None,
) -> list[dict[str, str]]:
    """用户消息的分块列表。顺序即设计（见模块 docstring 五层）。

    `build_messages` 只负责把 content 用空行拼起来；测试台要逐块展示与计量，
    所以这里先产出结构，避免"页面另拼一份、与真实发送内容对不上"。
    """
    blocks: list[dict[str, str]] = [
        {"label": "可用表结构", "content": render_schema(schema, ctx)},
    ]

    dict_block = render_dictionary(ctx)
    if dict_block:
        blocks.extend(_split_dictionary(dict_block))

    time_block = render_time_block(question, today)
    if time_block:
        blocks.append({"label": "时间基准", "content": time_block})

    if few_shot:
        examples = [f"问：{q}\nSQL：{s}" for q, s in few_shot]
        blocks.append(
            {
                "label": "示例",
                "content": "【示例】（仅示范输出格式，不要照抄表名与条件）\n" + "\n\n".join(examples),
            }
        )

    if history:
        blocks.append(
            {"label": "上一轮的错误反馈", "content": "【上一轮的错误反馈】\n" + "\n".join(f"- {h}" for h in history)}
        )

    blocks.append({"label": "问题", "content": f"【问题】\n{question}\n\n【SQL】"})
    return blocks


def assemble(blocks: list[dict[str, str]]) -> list[dict[str, str]]:
    """分块 → [system, user]。拼接口径唯一，`build_messages` 与 `generate` 共用。"""
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": "\n\n".join(b["content"] for b in blocks)},
    ]


def build_messages(
    question: str,
    schema: dict[str, Any],
    ctx: DictionaryContext,
    history: list[str] | None = None,
    *,
    few_shot: list[tuple[str, str]] | None = None,
    today: date | None = None,
) -> list[dict[str, str]]:
    """返回 [system, user]。`layers` 记录每块字符数，用于盯 Prompt 体量（NFR-04）。"""
    blocks = build_blocks(question, schema, ctx, history, few_shot=few_shot, today=today)
    return assemble(blocks)


def measure_layers(messages: list[dict[str, str]]) -> dict[str, int]:
    """粗粒度分块计量：system（规则+方言）/ user 各块。够用来发现"某块突然变胖"。"""
    system = messages[0]["content"]
    parts = system.split("\n\n")
    user = messages[1]["content"]
    layers = {
        "system_rules": len(parts[0]),
        "dialect_rules": len(parts[1]) if len(parts) > 1 else 0,
        "output_rules": len(parts[2]) if len(parts) > 2 else 0,
    }
    for block in user.split("\n\n【"):
        head = block.split("】", 1)[0].lstrip("【")
        layers[f"user:{head[:8]}"] = len(block)
    return layers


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
    *,
    few_shot: list[tuple[str, str]] | None = None,
    today: date | None = None,
) -> Generation:
    blocks = build_blocks(question, schema, ctx, history, few_shot=few_shot, today=today)
    messages = assemble(blocks)
    prompt_chars = sum(len(m["content"]) for m in messages)
    result = client.chat(messages)
    sql = extract_sql(result.text)
    insufficient = sql.startswith(SQL_MARKER)
    layers = measure_layers(messages)
    log.info(
        "生成完成 chars={} tokens={} insufficient={} 结构块={} 知识块={}",
        prompt_chars, result.tokens, insufficient,
        layers.get("user:可用表结构", 0),
        sum(v for k, v in layers.items() if k.startswith("user:") and "可用表结构" not in k),
    )
    return Generation(
        sql="" if insufficient else sql,
        raw_text=result.text,
        insufficient=insufficient,
        llm=result,
        prompt_chars=prompt_chars,
        layers=layers,
        blocks=blocks,
    )
