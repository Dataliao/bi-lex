"""问答：主链路的唯一入口。

只把 `engine` 的结果转成 dict 出去 —— 不加工、不补字段。
`include_detail` 决定要不要带上链路中间结果（测试台用），引擎侧已经分好，
这一层只负责透传。
"""

from __future__ import annotations

from typing import Any


def query(
    question: str, *, include_detail: bool = False, use_vector: bool = True
) -> dict[str, Any]:
    """一次完整问答（归一化 → 召回 → 生成/复用 → 守卫 → 执行 → 修复）。"""
    from engine.pipeline import answer

    return answer(question, include_detail=include_detail, use_vector=use_vector).to_dict()
