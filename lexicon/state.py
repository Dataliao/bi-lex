"""词典条目状态机（四态）。

`candidate → active → stale → deprecated`（`stale → active` 可回温，`deprecated → active` 可纠错）

相比旧版六态，砍掉两个**没有驱动流程**的状态：
- `validating`：属于"回放验证中"，回放与变更集已随精简一并移除，留着就是永不为真的空态；
- `rolled_back`：属于"整条变更集回滚"，没有版本表与变更集就没有这个语义，
  作废即 `deprecated`（误删可 `deprecated → active` 恢复）。

两条必须守住的规则：
1. **迁移用显式字典**，非法迁移抛异常，不能被默默忽略；
2. **冷启动一律 candidate**。任何"看起来能用就设 active"的捷径都会让审核形同虚设。
"""

from __future__ import annotations

from typing import Final

STATES: Final[tuple[str, ...]] = (
    "candidate",   # 新产出，未经复核
    "active",      # 生效，进入发布快照
    "stale",       # 过期/待复核：**降权但不摘出召回池**
    "deprecated",  # 确认作废
)

TRANSITIONS: Final[dict[str, frozenset[str]]] = {
    "candidate": frozenset({"active", "deprecated"}),
    "active": frozenset({"stale", "deprecated"}),
    "stale": frozenset({"active", "deprecated"}),
    "deprecated": frozenset({"active"}),
}

# 会进发布快照、被检索到的状态。
# `stale` 仍在里面：作废需要人明确判断，不能靠时间自动下架。
RETRIEVABLE: Final[frozenset[str]] = frozenset({"active", "stale"})


class IllegalTransition(RuntimeError):
    """非法状态迁移。**必须抛** —— 静默忽略会让状态机变成装饰。"""


def can_transition(src: str, dst: str) -> bool:
    if src not in TRANSITIONS:
        raise IllegalTransition(f"未知状态：{src}")
    if dst not in TRANSITIONS:
        raise IllegalTransition(f"未知状态：{dst}")
    return dst in TRANSITIONS[src]


def ensure_transition(src: str, dst: str) -> None:
    if src == dst:
        raise IllegalTransition(f"{src} → {dst} 是空迁移，没有意义")
    if not can_transition(src, dst):
        raise IllegalTransition(
            f"非法迁移 {src} → {dst}；允许的下一步：{sorted(TRANSITIONS.get(src, []))}"
        )
