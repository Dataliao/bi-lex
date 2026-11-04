"""修复：S2 只留桩。

为什么先留桩：修复策略一旦写进去，就会想"顺手再补两条规则"，
而 S2 的验收标准是链路贯通，不是修好多少题。桩把接口定住，S7 再填实现。

接口约定（S7 会真正实现）：
- 语法错误 / 列不存在：最多重试 `max_repair_attempts` 次，把错误原文作为 history 回喂；
- 值不匹配：只允许在同一 entity 的别名集合内换值，换的值必须来自白名单；
- 每次动作写 `repair_log`，`whitelist_hit` 如实记录。
"""

from __future__ import annotations

from dataclasses import dataclass

from engine.execute import ExecResult
from telemetry.logger import get_logger

log = get_logger(__name__)


@dataclass
class RepairDecision:
    should_retry: bool
    history: list[str]
    note: str


def decide(question: str, sql: str, result: ExecResult, attempt: int) -> RepairDecision:
    if result.ok:
        return RepairDecision(False, [], "执行成功，无需修复")
    if attempt >= 1:
        return RepairDecision(False, [], "S2 桩：不做多轮修复")
    return RepairDecision(False, [f"{result.error_type}: {result.error_message}"], "S2 桩：仅记录不重试")
