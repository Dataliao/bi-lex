"""三级判据（D5）+ 结果归一。

判据只回答一个问题：**这次修订值不值得上线**。34 题阶段受影响子集常只有 3~8 题，
统计效力天然不足，所以这里做的是"分档"，不是"判定"：

| 情形 | 档位 | 处置 |
|---|---|---|
| 没有一道退步，且有题变对 | `accept` | 可签署 |
| 有题退步，且退步数 ≥ 变对数 | `reject` | 直接拒 |
| 有题退步但也有净收益，或完全没变化 | `needs_review` | 人看 |

McNemar 只作为**参考值**记录，不参与分档 —— 3~8 题的样本上 p 值几乎必然 >0.05，
用它当门槛会把所有变更都送进"人看"，等于没有判据。真正检验判据效度的是 S10 的 E3。
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

ACCEPT = "accept"
REJECT = "reject"
NEEDS_REVIEW = "needs_review"

MAX_NUMERIC_DECIMALS = 4


def normalize_rows(rows: list[list[Any]], columns: list[str] | None = None) -> list[tuple[str, ...]]:
    """结果归一：**顺序无关 + 数值四舍五入 + 文本 lower + 空值统一标记**。

    为什么必须做：同一份答案换个 `ORDER BY`、差 1e-9 的浮点、大小写不同，
    都会让"结果一致"变成假否定。空结果不特殊处理 —— 空 vs 空算一致。
    """
    out = [(tuple(_cell(v) for v in row)) for row in rows]
    return sorted(out)


def _cell(value: Any) -> str:
    if value is None:
        return "∅"
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, (int, float, Decimal)):
        try:
            number = Decimal(str(value))
        except InvalidOperation:
            return str(value).strip().lower()
        quant = Decimal(1).scaleb(-MAX_NUMERIC_DECIMALS)
        return f"{number.quantize(quant).normalize():f}"
    if isinstance(value, (list, tuple)):
        return "[" + ",".join(_cell(v) for v in value) + "]"
    return str(value).strip().lower()


def same_result(
    got: tuple[list[str], list[list[Any]]],
    want: tuple[list[str], list[list[Any]]],
) -> bool:
    """只比**行内容**，不比列名。

    列名是模型自由起的（`c` / `订单数` / `cnt`），比列名会把正确结果判成错；
    而列的顺序与数量由 SELECT 决定，行内容一致就说明取数口径一致。
    """
    return normalize_rows(got[1]) == normalize_rows(want[1])


@dataclass
class Verdict:
    verdict: str
    improved: list[str] = field(default_factory=list)   # 旧错新对
    regressed: list[str] = field(default_factory=list)  # 旧对新高错
    unchanged: list[str] = field(default_factory=list)
    mcnemar_p: float | None = None
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "verdict": self.verdict,
            "improved": self.improved,
            "regressed": self.regressed,
            "unchanged_count": len(self.unchanged),
            "mcnemar_p": self.mcnemar_p,
            "note": self.note,
        }


def judge(before: dict[str, bool], after: dict[str, bool]) -> Verdict:
    """`before` / `after`：题号 → 是否答对。只比较两边都存在的题。"""
    shared = sorted(set(before) & set(after))
    improved = [q for q in shared if not before[q] and after[q]]
    regressed = [q for q in shared if before[q] and not after[q]]
    unchanged = [q for q in shared if before[q] == after[q]]

    b, c = len(regressed), len(improved)
    p = mcnemar_exact(b, c)
    detail = f"变对 {c} 题、退步 {b} 题、不变 {len(unchanged)} 题（共 {len(shared)} 题）"

    if not shared:
        return Verdict(NEEDS_REVIEW, note="没有可比对的重叠题", mcnemar_p=p)
    if b == 0 and c > 0:
        return Verdict(ACCEPT, improved, regressed, unchanged, p, detail + "；无退步，可签署")
    if c == 0 and b > 0:
        return Verdict(REJECT, improved, regressed, unchanged, p, detail + "；只退不进，拒绝")
    if b == 0 and c == 0:
        return Verdict(NEEDS_REVIEW, improved, regressed, unchanged, p, detail + "；无任何变化")
    if b > c:
        return Verdict(REJECT, improved, regressed, unchanged, p, detail + "；退步多于收益，拒绝")
    if b == c:
        return Verdict(NEEDS_REVIEW, improved, regressed, unchanged, p, detail + "；进退相抵，需人看")
    return Verdict(NEEDS_REVIEW, improved, regressed, unchanged, p, detail + "；有净收益但有退步，需人看")


def mcnemar_exact(b: int, c: int) -> float:
    """精确二项检验（双侧）。b/c 是不一致对数，只它们进检验。"""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / (2 ** n)
    return round(min(1.0, 2 * tail), 4)
