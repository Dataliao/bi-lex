"""发布快照的完整性：冗余计数必须等于内容实际条数。

为什么单独测这一条：`lex_release.entry_count` 是冗余字段，读的时候不值得再数一遍，
所以它必须"构建时写对 + 读到时不怀疑"。曾经它漏算了关系条目，
导致 `/api/lexicon/status` 报 293 而 `/healthz`（读 bundle）报 311 ——
同一件事两个数字，而且不报错。冗余字段不带校验，迟早会和事实分叉。
"""

from __future__ import annotations

import json

import pytest
from sqlalchemy import text

from db.session import get_system_engine


def _current_release():
    with get_system_engine().connect() as conn:
        row = conn.execute(
            text("select id, content, entry_count, alias_count from lex_release where is_current = 1")
        ).first()
    return row


def test_current_release_counts_match_content() -> None:
    row = _current_release()
    if row is None:
        pytest.skip("还没有任何发布快照")
    release_id, content, entry_count, alias_count = row

    ct = json.loads(content) if isinstance(content, str) else content
    expected_entries = sum(len(ct.get(k) or []) for k in ("terms", "values", "metrics", "relations"))
    expected_aliases = sum(
        len(item.get("aliases") or [])
        for bucket in ("terms", "values", "metrics")
        for item in (ct.get(bucket) or [])
    )

    assert entry_count == expected_entries, f"发布 {release_id} 条目计数与内容不符"
    assert alias_count == expected_aliases, f"发布 {release_id} 别名计数与内容不符"


def test_only_one_current_release() -> None:
    """`current_uk` 唯一索引的语义验证：最多一行为真。"""
    with get_system_engine().connect() as conn:
        n = conn.execute(text("select count(*) from lex_release where is_current = 1")).scalar()
    assert n <= 1
