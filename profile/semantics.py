"""L2 事实层的两个派生字段：语义类型与命名特征，以及置信度的乘积式。

为什么不用大模型判类型：这是**可从名字与类型推出来的**东西，
用模型判会引入不可复算的随机性，而置信度要参与后续"该不该信这条知识"的判定。
规则法错得明确，模型法错得安静 —— 这里选前者。
"""

from __future__ import annotations

import re
from typing import Any

SEMANTIC_TYPES = (
    "identifier",  # 主键 / 外键
    "amount",      # 金额、价格、费用
    "quantity",    # 件数、库存、次数
    "time",        # 日期、时间戳
    "boolean",     # 是/否
    "enum",        # 小基数字符串/整型，带业务含义
    "rate",        # 比率、占比
    "text",        # 名称、描述、地址
)

AMOUNT_TOKENS = ("amount", "price", "fee", "cost", "total", "paid", "refund", "balance", "salary", "revenue")
QUANTITY_TOKENS = ("quantity", "qty", "count", "num", "stock", "times", "item_count", "score")
TIME_TOKENS = ("date", "time", "at", "created", "updated", "start", "end", "expire")
RATE_TOKENS = ("rate", "ratio", "percent", "pct", "discount")
BOOL_PREFIXES = ("is_", "has_", "can_", "allow_", "enabled")
TEXT_TOKENS = ("name", "title", "desc", "remark", "comment", "address", "email", "phone", "url", "code")

_NUMERIC = {"int", "bigint", "smallint", "tinyint", "mediumint", "decimal", "numeric", "float", "double", "bit"}
_TIME = {"date", "datetime", "timestamp", "time", "year"}
_TEXT = {"char", "varchar", "text", "tinytext", "mediumtext", "longtext", "json", "enum", "set"}


def naming_features(column: str) -> dict[str, Any]:
    """命名特征：分词、前后缀、是否下划线、是否带业务语义词。

    只做可解释的特征，不做 embedding —— 这些特征要能被人工复核。
    """
    tokens = [t for t in re.split(r"[_\W]+", column.lower()) if t]
    joined = column.lower()
    return {
        "tokens": tokens,
        "token_count": len(tokens),
        "is_snake": "_" in column,
        "has_id_suffix": joined.endswith("_id"),
        "has_amount_token": any(t in joined for t in AMOUNT_TOKENS),
        "has_quantity_token": any(t in joined for t in QUANTITY_TOKENS),
        "has_time_token": any(t in joined for t in TIME_TOKENS),
        "has_rate_token": any(t in joined for t in RATE_TOKENS),
        "has_bool_prefix": joined.startswith(BOOL_PREFIXES),
        "has_text_token": any(t in joined for t in TEXT_TOKENS),
        "prefix": tokens[0] if tokens else "",
    }


def classify_semantic_type(
    *,
    column: str,
    data_type: str,
    distinct_count: int | None,
    is_primary_key: bool,
    is_foreign_key: bool,
    comment: str = "",
) -> str:
    """按"主键/外键 → 时间 → 布尔 → 金额 → 数量 → 比率 → 枚举 → 文本"的优先级判一次。

    顺序有讲究：`order_date` 同时命中 time，`is_active` 同时是 tinyint，
    先判更具体的语义能避免被宽泛规则吃掉。
    """
    name = column.lower()
    base = data_type.lower().split("(")[0]

    if is_primary_key or is_foreign_key or name.endswith("_id"):
        return "identifier"
    if base in _TIME or any(t in name for t in ("date", "time")) or name.endswith("_at"):
        return "time"
    if name.startswith(BOOL_PREFIXES) or base == "bit":
        return "boolean"
    if any(t in name for t in AMOUNT_TOKENS):
        return "amount"
    if any(t in name for t in RATE_TOKENS):
        return "rate"
    if any(t in name for t in QUANTITY_TOKENS):
        return "quantity"
    if (
        distinct_count is not None
        and 0 < distinct_count <= 20
        and (base in _NUMERIC or base in _TEXT)
        and comment
    ):
        return "enum"
    if base in _TEXT or any(t in name for t in TEXT_TOKENS):
        return "text"
    if base in _NUMERIC:
        return "quantity"
    return "text"


# --------------------------------------------------------------------------
# 置信度：乘积式（M-02 §6.3）
# --------------------------------------------------------------------------
def column_confidence(
    *,
    semantic_type: str,
    data_type: str,
    null_rate: float | None,
    distinct_count: int | None,
    has_comment: bool,
    has_samples: bool,
    f_base: float = 1.0,
) -> float:
    """`f_base × f_type × f_null × f_enum × f_naming`，各因子都在 (0, 1]。

    这些因子是**可解释的手工标定值**，不是拟合出来的 —— 论文里要能逐条说清为什么是 0.9 而不是 0.8。
    """
    base = data_type.lower().split("(")[0]
    f_type = 1.0
    if semantic_type == "time" and base not in _TIME:
        f_type = 0.6
    elif semantic_type == "boolean" and base not in _NUMERIC:
        f_type = 0.6
    elif semantic_type in ("amount", "rate", "quantity") and base not in _NUMERIC:
        f_type = 0.7

    f_null = 1.0 if null_rate is None else max(0.5, 1.0 - float(null_rate) * 0.5)

    f_enum = 1.0
    if semantic_type == "enum" and (distinct_count is None or distinct_count > 20):
        f_enum = 0.7

    f_naming = 1.0 if has_comment else 0.85
    if not has_samples:
        f_naming *= 0.9

    value = f_base * f_type * f_null * f_enum * f_naming
    return round(min(max(value, 0.01), 1.0), 4)
