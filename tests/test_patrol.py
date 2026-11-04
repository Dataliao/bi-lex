"""巡检与审计的库级测试。

两个 fixture 负责"用完复原"：测试会真的把条目打成 stale、真的重建快照，
不还原的话后续测试会看到被改过的世界（这类污染最难查）。
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from config.settings import settings
from db.models import LexAudit, LexEntity, QueryTrace
from db.session import system_session
from engine import audit, patrol
from lexicon.store import build_snapshot, current_snapshot_id, load_snapshot

TARGET_NAME = "addresses.region=华东"


def _target() -> LexEntity:
    with system_session() as s:
        return s.execute(select(LexEntity).filter_by(name=TARGET_NAME)).scalar_one()


@pytest.fixture()
def restore_target():
    """记录目标条目的状态/时间，测完恢复并重建快照。"""
    snapshot_before = current_snapshot_id()
    with system_session() as s:
        row = s.execute(select(LexEntity).filter_by(name=TARGET_NAME)).scalar_one()
        before = (row.status, row.last_verified_at, row.valid_from, row.valid_to)
    yield
    with system_session() as s:
        row = s.execute(select(LexEntity).filter_by(name=TARGET_NAME)).scalar_one()
        row.status, row.last_verified_at, row.valid_from, row.valid_to = before
    if current_snapshot_id() != snapshot_before:
        build_snapshot(created_by="test-restore", note="恢复")


def _age(entity_name: str, days: int) -> None:
    with system_session() as s:
        row = s.execute(select(LexEntity).filter_by(name=entity_name)).scalar_one()
        row.last_verified_at = datetime.now() - timedelta(days=days)


# --------------------------------------------------------------------------
# 巡检
# --------------------------------------------------------------------------
def test_dry_run_changes_nothing(restore_target) -> None:
    _age(TARGET_NAME, settings.freshness_stale_days + 10)
    status_before = _target().status
    report = patrol.run(dry_run=True, rebuild=False)
    assert report.dry_run
    assert TARGET_NAME in report.stale_marked
    assert _target().status == status_before, "试运行不许写库"


def test_patrol_marks_stale_but_keeps_it_retrievable(restore_target) -> None:
    """S9 验收①：过期条目权重下降，但仍在召回池。"""
    _age(TARGET_NAME, settings.freshness_stale_days + 10)
    report = patrol.run(today=date.today())
    assert TARGET_NAME in report.stale_marked
    assert _target().status == "stale"

    bundle = load_snapshot()
    names = {item["name"] for item in bundle.values}
    assert TARGET_NAME in names, "过期条目不能被摘出召回池"

    item = next(i for i in bundle.values if i["name"] == TARGET_NAME)
    assert item["status"] == "stale"


def test_verify_restores_active(restore_target) -> None:
    _age(TARGET_NAME, settings.freshness_stale_days + 10)
    patrol.run(today=date.today())
    entity_id = _target().id

    result = patrol.verify(entity_id, operator="test", valid_days=30)
    assert result["status_before"] == "stale" and result["status_after"] == "active"
    assert _target().status == "active"
    assert _target().valid_to is not None


def test_patrol_audits_itself(restore_target) -> None:
    _age(TARGET_NAME, settings.freshness_stale_days + 10)
    patrol.run(today=date.today())
    with system_session() as s:
        actions = {
            row.action
            for row in s.execute(
                select(LexAudit).order_by(LexAudit.id.desc()).limit(20)
            ).scalars()
        }
    assert "patrol_run" in actions
    assert "transition" in actions


# --------------------------------------------------------------------------
# 复核队列
# --------------------------------------------------------------------------
def test_rewrite_rate_queues_and_dedupes(restore_target) -> None:
    entity_id = _target().id
    tag = uuid.uuid4().hex[:8]
    made: list[str] = []
    with system_session() as s:
        for i in range(settings.patrol_min_hits + 1):
            trace_id = f"test-queue-{tag}-{i}"
            made.append(trace_id)
            s.add(
                QueryTrace(
                    trace_id=trace_id, question="测试：命中后仍失败", path="generated",
                    exec_ok=False, hit_entity_ids=[entity_id], repair_count=0,
                    error_type="unknown_column",
                )
            )

    try:
        stats = patrol.rewrite_stats(days=1)
        assert stats[entity_id]["hits"] >= settings.patrol_min_hits
        assert stats[entity_id]["rate"] >= settings.patrol_rewrite_rate

        first = patrol.run(rebuild=False)
        assert any(q["entity_id"] == entity_id for q in first.review_queued)

        second = patrol.run(rebuild=False)
        assert not any(q["entity_id"] == entity_id for q in second.review_queued), "未处理的复核不该重复入队"
    finally:
        # 审计表只读（触发器），"收拾现场"也只能靠追加一条已处理记录
        patrol.resolve_review(entity_id, operator="test", note="测试清理")
        with system_session() as s:
            for trace_id in made:
                s.execute(text("DELETE FROM query_trace WHERE trace_id = :t"), {"t": trace_id})


def test_resolve_review_appends_and_clears_queue(restore_target) -> None:
    """只读审计下，"已处理"只能追加一条记录 —— 队列要看两种记录哪条更晚。"""
    entity_id = _target().id
    with system_session() as s:
        s.add(
            LexAudit(
                actor="test", action="review_queued", target=f"entity:{entity_id}",
                payload={"hits": 9, "bad": 5, "rate": 0.56, "reason": "测试"},
            )
        )
    assert any(r["entity_id"] == entity_id for r in patrol.review_queue())

    patrol.resolve_review(entity_id, operator="test", note="已重核")
    assert not any(r["entity_id"] == entity_id for r in patrol.review_queue())

    with system_session() as s:
        rows = list(
            s.execute(
                select(LexAudit).filter_by(action="review_resolved", target=f"entity:{entity_id}")
            ).scalars()
        )
    assert rows and rows[-1].payload["note"] == "已重核"


# --------------------------------------------------------------------------
# 审计
# --------------------------------------------------------------------------
def test_trace_audit_reports_versions() -> None:
    with system_session() as s:
        row = s.execute(
            text(
                "SELECT trace_id FROM query_trace "
                "WHERE hit_entity_ids IS NOT NULL AND JSON_LENGTH(hit_entity_ids) > 0 "
                "ORDER BY id DESC LIMIT 1"
            )
        ).first()
    if row is None:
        pytest.skip("没有带命中条目的痕迹")

    result = audit.trace_audit(row[0])
    assert result is not None
    assert result.hits
    assert all(h["version_no"] is not None for h in result.hits), "每条命中都要能追到当时版本"


def test_entity_traces_is_exact_not_fuzzy(restore_target) -> None:
    """JSON_CONTAINS 精确匹配：查 entity 1 不能把 entity 12 的痕迹也算进来。"""
    tag = uuid.uuid4().hex[:8]
    made = [f"test-exact-{tag}-1", f"test-exact-{tag}-12"]
    with system_session() as s:
        for trace_id, eid in zip(made, (1, 12)):
            s.add(
                QueryTrace(
                    trace_id=trace_id, question="精确匹配测试", path="generated",
                    exec_ok=True, hit_entity_ids=[eid], repair_count=0,
                )
            )
    try:
        hits_1 = audit.entity_traces(1, limit=50)
        assert any(t["trace_id"] == made[0] for t in hits_1)
        assert not any(t["trace_id"] == made[1] for t in hits_1)
    finally:
        with system_session() as s:
            for trace_id in made:
                s.execute(text("DELETE FROM query_trace WHERE trace_id = :t"), {"t": trace_id})


def test_entity_profile_contains_version_chain() -> None:
    profile = audit.entity_profile(_target().id)
    assert profile is not None
    assert profile["versions"], "版本链不能为空"
    assert profile["evidences"], "证据卡不能为空"


def test_audit_table_rejects_update_and_delete() -> None:
    """S9 验收③：审计只读，靠数据库触发器，不靠代码自律。"""
    with system_session() as s:
        for sql in ("UPDATE lex_audit SET actor='x' WHERE id=1", "DELETE FROM lex_audit WHERE id=1"):
            with pytest.raises(DBAPIError):
                s.execute(text(sql))
            s.rollback()
