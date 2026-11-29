"""挖掘模块：把"一条正确的问答对"反推成可复用的知识。

链路位置：**离线**。在线问答永远不写知识，这里产出的也只是"待审候选"。

    (问题, 正确 SQL) + 涉及表的画像
        → agent.mine()        模型产出三类知识（术语 / 同义词 / 口径）
        → validate.apply()    三闸校验，不过的一条都不留
        → store.persist()     落成 draft 变更集（**不写 lex_entry**）
        → 人工审核            逐条采纳 / 驳回
        → changeset.approve() 写条目 + 重建发布

为什么要人审：挖掘的输入是"一个 SQL 恰好答对了这个问题"，它证明的是
"这个 SQL 能跑通"，**不是**"这条 SQL 蕴含这条口径"。模型的解释经常过度概括
（看到 `WHERE status <> 4` 就写"统计营收必须排除已退款"），这种句子一旦进了
`usage_rule`，错的是整类题 —— 比没挖到更贵。所以产出只能是候选。
"""

from __future__ import annotations

from engine.mining.agent import MineOutcome, MiningError, mine
from engine.mining.store import persist_changeset

__all__ = ["mine", "MineOutcome", "MiningError", "persist_changeset"]
