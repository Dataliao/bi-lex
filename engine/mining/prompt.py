"""挖掘 Prompt。与生成侧（`engine/context.py`）**故意分开**：两者口径不同。

生成侧要的是"把已知知识塞进上下文"，挖掘侧要的是"从一条正确 SQL 里读出隐含口径"。
混用一个模板的结果是两边都写不干净 —— 生成侧会开始"自由发挥"，
挖掘侧会开始"照抄规则原文"。
"""

from __future__ import annotations

MINING_SYSTEM = """你是 BI 知识库的整理员。给你一条**业务问题**和它对应的**正确 SQL**，
你要从这条 SQL 里读出可复用的知识，供以后遇到类似问题时少走弯路。

只产出三类知识，且都必须能从这条 SQL 里看出来：

1. 术语（terms）：某个字段在业务上叫什么、是什么意思。
2. 同义词（synonyms）：用户可能怎么说这个字段（口语、简称、行业说法）。
3. 口径（rules）：这条 SQL 体现了什么统计约定（过滤条件、口径选择、聚合方式）。

硬性要求：

- **只写 SQL 里真的出现过的列**。没出现的列一律不要提，不要"顺手补全"。
- `biz_desc` 只写"这列是什么"（事实）。**绝不写"什么时候该过滤/聚合"**（那是 rules）。
- `usage_rule` 只写口径，**不准出现 SQL 关键字或片段**（SELECT/WHERE/JOIN/=/> 等）。
  写成给人看的一句话，例如"统计营收时排除已退款订单"，而不是"WHERE status <> 4"。
- 同义词必须是**业务说法**，不能是列名本身，也不能是单个字。没有就给空数组。
- 口径要克制：只有 SQL 里明确体现了某个约定时才写。**拿不准就不要写** ——
  错的口径会让一整类题都答错，比没有这条知识更糟。
- 每个产出都带 `confidence`（0~1），按"这条 SQL 对这个结论的支撑强度"打分。

只输出 JSON，不要解释：

{
  "terms": [
    {"name": "orders.total_amount", "business_name": "订单金额",
     "biz_desc": "订单应付总额，等于商品金额减优惠加运费", "confidence": 0.9}
  ],
  "synonyms": [
    {"term": "orders.total_amount", "alias": "客单价", "reason": "SQL 中按订单求平均", "confidence": 0.6}
  ],
  "rules": [
    {"target": "orders.paid_amount", "usage_rule": "统计实际收入时用实付金额而非订单金额",
     "evidence": "SQL 中对该列做了 SUM", "confidence": 0.8}
  ]
}

三类都可以为空数组。空数组是**正确答案**，不是失败。"""


def build_user_prompt(question: str, sql: str, schema_block: str) -> str:
    """把问题、SQL、结构摘要拼成一条用户消息。"""
    parts = [
        "【业务问题】",
        question.strip(),
        "",
        "【对应的正确 SQL】",
        sql.strip(),
    ]
    if schema_block.strip():
        parts += ["", "【涉及的表结构（含取值分布）】", schema_block.strip()]
    parts += [
        "",
        "请按系统提示的 JSON 格式产出知识。只写能从上面这条 SQL 看出来的内容；",
        "看不出来就给空数组。",
    ]
    return "\n".join(parts)
