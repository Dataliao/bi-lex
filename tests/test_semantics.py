"""语义类型与命名特征：规则法要能被人工复核，所以每条判定都写清顺序理由。"""

from __future__ import annotations

import pytest

from profile.semantics import classify_semantic_type, column_confidence, naming_features


@pytest.mark.parametrize(
    ("column", "dtype", "distinct", "is_pk", "is_fk", "expected"),
    [
        ("order_id", "bigint", 5000, True, False, "identifier"),
        ("customer_id", "bigint", 1000, False, True, "identifier"),
        ("order_date", "date", 900, False, False, "time"),          # 名字含 date，先于数量
        ("created_at", "datetime", 4000, False, False, "time"),
        ("is_active", "tinyint", 2, False, False, "boolean"),        # 先于 enum
        ("total_amount", "decimal(12,2)", 4000, False, False, "amount"),
        ("unit_price", "decimal(12,2)", 300, False, False, "amount"),
        ("refund_amount", "decimal(12,2)", 800, False, False, "amount"),
        ("discount_rate", "decimal(5,4)", 30, False, False, "rate"),
        ("quantity", "int", 20, False, False, "quantity"),
        ("product_name", "varchar", 300, False, False, "text"),
    ],
)
def test_classify(column, dtype, distinct, is_pk, is_fk, expected) -> None:
    got = classify_semantic_type(
        column=column, data_type=dtype, distinct_count=distinct,
        is_primary_key=is_pk, is_foreign_key=is_fk, comment="某业务含义",
    )
    assert got == expected


def test_enum_requires_comment_and_small_cardinality() -> None:
    """没有注释的小基数列不判 enum —— 否则 `level` 这类数字码会被当成标签。"""
    with_comment = classify_semantic_type(
        column="status", data_type="varchar", distinct_count=6,
        is_primary_key=False, is_foreign_key=False, comment="订单状态",
    )
    without_comment = classify_semantic_type(
        column="status", data_type="varchar", distinct_count=6,
        is_primary_key=False, is_foreign_key=False, comment="",
    )
    assert with_comment == "enum"
    assert without_comment == "text"


def test_naming_features_tokens_and_flags() -> None:
    f = naming_features("total_paid_amount")
    assert f["tokens"] == ["total", "paid", "amount"]
    assert f["is_snake"] is True
    assert f["has_amount_token"] is True
    assert naming_features("customer_id")["has_id_suffix"] is True
    assert naming_features("is_default")["has_bool_prefix"] is True


def test_confidence_decays_with_missing_evidence() -> None:
    strong = column_confidence(
        semantic_type="amount", data_type="decimal(12,2)", null_rate=0.0,
        distinct_count=4000, has_comment=True, has_samples=True,
    )
    weak = column_confidence(
        semantic_type="amount", data_type="decimal(12,2)", null_rate=0.9,
        distinct_count=4000, has_comment=False, has_samples=False,
    )
    assert 0 < weak < strong <= 1.0


def test_confidence_penalises_type_mismatch() -> None:
    """语义说时间、类型是字符串 —— 这类矛盾必须降权，不能等权重信。"""
    ok = column_confidence(
        semantic_type="time", data_type="datetime", null_rate=0.0,
        distinct_count=900, has_comment=True, has_samples=True,
    )
    bad = column_confidence(
        semantic_type="time", data_type="varchar", null_rate=0.0,
        distinct_count=900, has_comment=True, has_samples=True,
    )
    assert bad < ok
