"""词典条目状态机（M3）。

六态：`candidate → validating → active → stale → deprecated → rolled_back`

两条必须守住的规则（计划 §3.2 S5）：
1. **迁移用显式字典**，不在代码里散落 if/else —— 非法迁移要抛异常，而不是被默默忽略；
2. **冷启动一律 candidate**。任何"看起来能用就设 active"的捷径都会让审核形同虚设，
   而审核是这套系统里唯一的成本闸门。
"""

from __future__ import annotations

from typing import Final

STATES: Final[tuple[str, ...]] = (
    "candidate",   # 新产出，未经证据复核
    "validating",  # 正在回放/复核
    "active",      # 生效，进入快照
    "stale",       # 已过期/待复核：**降权但不摘出召回池**（S9 明确禁止"过期即下架"）
    "deprecated",  # 确认作废
    "rolled_back", # 已被回滚（保留痕迹，不再参与检索）
)

TRANSITIONS: Final[dict[str, frozenset[str]]] = {
    "candidate": frozenset({"validating", "deprecated"}),
    "validating": frozenset({"active", "candidate", "deprecated"}),
    "active": frozenset({"stale", "deprecated", "rolled_back"}),
    "stale": frozenset({"active", "deprecated"}),
    "deprecated": frozenset({"active"}),   # 误删可恢复，但要走一次显式迁移
    "rolled_back": frozenset({"candidate"}),
}

# 会进快照、被检索到的状态。
# ⚠️ `stale` 在这里是**故意**的：S9 的禁止项是"过期即下架"，因为过期条目常常仍然正确，
# 直接摘掉会误伤。它进快照但召回时按权重因子降权（`lexicon/freshness.py`）。
RETRIEVABLE: Final[frozenset[str]] = frozenset({"active", "validating", "stale"})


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
