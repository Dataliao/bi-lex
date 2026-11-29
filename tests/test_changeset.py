"""变更集的审核与上线 —— 连真库的集成测试（与仓库其它测试同一风格）。

覆盖四条"最危险"的路径：
1. 正常链路：draft → decide → approve → 条目真的变了 + 新发布切了指针；
2. 冲突保护：`before` 与现值不一致时拒绝覆盖（别人的改动不能被静默替换）；
3. 空采纳不许签（会留下"什么都没改"的发布记录）；
4. 已签不能再签（release_id 会被覆盖，审计链就断了）。

用独立条目名（带随机后缀）隔离，结束统一清理 —— 不依赖固定测试数据。
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import delete, select

from db.models import Alias, Changeset, Entry
from db.session import system_session
from lexicon.changeset import (
    ChangesetError,
    ChangesetNotFound,
    approve,
    decide,
    detail,
    discard,
)
from lexicon.store import build_snapshot, upsert_entity


def _unique(name: str) -> str:
    return f"mining_test.{name}.{uuid.uuid4().hex[:8]}"


def _cleanup(names: list[str]) -> None:
    """删条目之后**必须重建发布**，否则当前快照里会残留已删除的测试条目。

    这里踩过一次：`approve` 在删除测试条目**之前**建了发布，测试结束后条目虽然清了，
    快照里那份内容还在，而且它就是当前指针指向的版本 —— 线上词典带着一条
    `mining_test.twice.xxx`。重建时内容哈希与干净状态一致，会**复用**已有发布
    （不新增版本），只是把指针切回去，所以不会刷出一串无意义的发布记录。
    """
    with system_session() as s:
        ids = [e.id for e in s.execute(select(Entry).where(Entry.name.in_(names))).scalars()]
        if ids:
            s.execute(delete(Alias).where(Alias.entry_id.in_(ids)))
            s.execute(delete(Entry).where(Entry.id.in_(ids)))
        s.execute(delete(Changeset).where(Changeset.title.like("测试挖掘:%")))
    build_snapshot(created_by="pytest", note="测试清理后恢复干净发布")


def _mk_entry_direct(name: str, *, biz_desc: str | None) -> None:
    with system_session() as s:
        upsert_entity(
            s,
            entity_type="term",
            name=name,
            table_name="mining_test",
            column_name=name.split(".")[-1],
            biz_desc=biz_desc,
            source="test",
            status="active",
        )


def _mk_changeset(name: str, before: str | None, after: str) -> int:
    with system_session() as s:
        cs = Changeset(
            title=f"测试挖掘:{name}",
            origin="mined",
            status="draft",
            payload={
                "changes": [
                    {
                        "op": "update_desc",
                        "entity_type": "term",
                        "name": name,
                        "kind": "term",
                        "before": before,
                        "after": after,
                        "confidence": 0.9,
                        "accepted": True,
                    }
                ],
                "source": {"question": "q", "sql": "SELECT 1"},
            },
        )
        s.add(cs)
        s.flush()
        return int(cs.id)


def test_full_flow_applies_and_publishes() -> None:
    name = _unique("flow")
    _mk_entry_direct(name, biz_desc="挖掘前的描述")
    cs_id = _mk_changeset(name, before="挖掘前的描述", after="挖掘后的描述")
    try:
        out = approve(cs_id, operator="pytest")
        assert out["applied"] == 1
        assert out["release_id"] > 0

        with system_session() as s:
            entry = s.execute(select(Entry).filter_by(name=name)).scalar_one()
            assert entry.biz_desc == "挖掘后的描述"
            assert entry.source == "mined"
            assert entry.verified_at is not None

        d = detail(cs_id)
        assert d["status"] == "signed" and d["release_id"] == out["release_id"]
    finally:
        _cleanup([name])


def test_conflict_refuses_overwrite() -> None:
    """审核期间条目被人改过：必须拒绝，不能静默覆盖别人的改动。"""
    name = _unique("conflict")
    _mk_entry_direct(name, biz_desc="挖掘时的描述")
    cs_id = _mk_changeset(name, before="挖掘时的描述", after="挖掘后的描述")
    try:
        # 模拟"审核期间别人改了"：绕过 changeset 直接改条目
        with system_session() as s:
            entry = s.execute(select(Entry).filter_by(name=name)).scalar_one()
            entry.biz_desc = "别人刚改的"

        with pytest.raises(ChangesetError) as exc:
            approve(cs_id, operator="pytest")
        assert "拒绝覆盖" in str(exc.value)
        # 批次留在 draft，可以重新审核或作废 —— 不是死状态
        assert detail(cs_id)["status"] == "draft"
    finally:
        _cleanup([name])


def test_conflict_is_skipped_not_batch_killing() -> None:
    """十条改动里一条冲突就全废，会让人放弃这套流程 —— 所以只跳过冲突那条。"""
    name_a, name_b = _unique("ok"), _unique("bad")
    _mk_entry_direct(name_a, biz_desc=None)
    _mk_entry_direct(name_b, biz_desc="旧描述")

    with system_session() as s:
        cs = Changeset(
            title="测试挖掘:two",
            origin="mined",
            status="draft",
            payload={
                "changes": [
                    {"op": "update_desc", "entity_type": "term", "name": name_a, "kind": "term",
                     "before": None, "after": "新描述", "confidence": 0.8, "accepted": True},
                    {"op": "update_desc", "entity_type": "term", "name": name_b, "kind": "term",
                     "before": "旧描述", "after": "新描述", "confidence": 0.8, "accepted": True},
                ],
                "source": {"question": "q", "sql": "SELECT 1"},
            },
        )
        s.add(cs)
        s.flush()
        cs_id = int(cs.id)

    try:
        with system_session() as s:
            entry = s.execute(select(Entry).filter_by(name=name_b)).scalar_one()
            entry.biz_desc = "被改过的旧描述"

        out = approve(cs_id, operator="pytest")
        assert out["applied"] == 1 and len(out["skipped"]) == 1
        assert out["skipped"][0]["name"].startswith(name_b)

        with system_session() as s:
            assert s.execute(select(Entry).filter_by(name=name_a)).scalar_one().biz_desc == "新描述"
    finally:
        _cleanup([name_a, name_b])


def test_no_accepted_change_cannot_sign() -> None:
    name = _unique("empty")
    _mk_entry_direct(name, biz_desc="原描述")
    cs_id = _mk_changeset(name, before="原描述", after="新描述")
    try:
        decide(cs_id, rejected=[0], operator="pytest")
        with pytest.raises(ChangesetError) as exc:
            approve(cs_id, operator="pytest")
        assert "一条都没有采纳" in str(exc.value)
        assert detail(cs_id)["status"] == "draft"
    finally:
        _cleanup([name])


def test_signed_changeset_cannot_be_signed_twice() -> None:
    name = _unique("twice")
    _mk_entry_direct(name, biz_desc=None)
    cs_id = _mk_changeset(name, before=None, after="一次上线")
    try:
        approve(cs_id, operator="pytest")
        with pytest.raises(ChangesetError) as exc:
            approve(cs_id, operator="pytest")
        assert "只有 draft 能上线" in str(exc.value)
    finally:
        _cleanup([name])


def test_out_of_range_index_is_rejected() -> None:
    cs_id = _mk_changeset(_unique("range"), None, "x")
    with pytest.raises(ChangesetError):
        decide(cs_id, accepted=[99], operator="pytest")


def test_discard_keeps_record() -> None:
    """作废不删记录：驳回的批次是"模型会怎么想错"的语料。"""
    cs_id = _mk_changeset(_unique("discard"), None, "x")
    out = discard(cs_id, operator="pytest")
    assert out["status"] == "discarded"
    with system_session() as s:
        row = s.get(Changeset, cs_id)
        assert row is not None and row.status == "discarded"


def test_unknown_changeset_is_404() -> None:
    with pytest.raises(ChangesetNotFound):
        approve(99999999, operator="pytest")
