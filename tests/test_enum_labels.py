"""枚举标签解析：把列注释里的「数字码 → 中文标签」挖出来。

这是 S10 三题诊断挖出的最贵的一条：`categories.level` 的注释写着
`层级：1=一级分类，2=二级分类`，但取值条目的 biz_desc 是空的，
于是 Prompt 里只剩 `categories.level = '1'，出现 10 次` —— 模型无从知道 1 是"一级"，
生成 `WHERE c.level = 1`（而 order_items.category_id 指向的是二级分类），查出空结果。

旧系统 B03/B06/C05/E06 栽在 `member_level` 数字码上，是同一个病。
"""

from __future__ import annotations

import pytest

from lexicon.bootstrap import _enum_labels


@pytest.mark.parametrize(
    ("comment", "expected"),
    [
        ("层级：1=一级分类，2=二级分类", {"1": "一级分类", "2": "二级分类"}),
        ("会员等级：1青铜 2白银 3黄金 4铂金（由 total_amount 派生）",
         {"1": "青铜", "2": "白银", "3": "黄金", "4": "铂金"}),
        ("0 表示未支付，1 表示已支付", {"0": "未支付", "1": "已支付"}),
    ],
)
def test_extracts_code_to_label(comment: str, expected: dict[str, str]) -> None:
    assert _enum_labels(comment) == expected


@pytest.mark.parametrize(
    "comment",
    [
        "父分类ID；一级分类为NULL",  # 没有码表
        "订单状态：待付款/已付款/已发货/已完成/已取消/已退款",  # 值本身就是中文
        "订单金额（元）；= goods_amount - discount_amount + shipping_fee",
        "",
    ],
)
def test_returns_empty_when_no_code_table(comment: str) -> None:
    """宁可不给标签，也不能瞎猜 —— 错误的映射比没有映射更难发现。"""
    assert _enum_labels(comment) == {}


def test_parenthesised_note_is_ignored() -> None:
    """括号里是补充说明（"（由 total_amount 派生）"），不该被当成第 5 个标签。"""
    labels = _enum_labels("会员等级：1青铜 2白银 3黄金 4铂金（由 total_amount 派生）")
    assert "由" not in labels.values()
    assert len(labels) == 4
