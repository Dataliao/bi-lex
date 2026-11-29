"""留痕与挖掘落库的集成测试。

留痕要验证的只有两件事：
1. `persist=True` 时真的写进去，而且 channel / qid / 修复动作如实带上；
2. `persist=False`（测试、脚本常用）时不写 —— 否则回归跑一轮，页面上的历史就没了。

挖掘落库要验证的是**隔离性**：挖出来的知识在审核前绝不能出现在 `lex_entry` 里。
预写候选会让"正在审核"和"已经生效"在库里长成一个样子 —— 旧闭环就是被这个搅坏的。
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import delete, select, text

from db.models import Alias, Changeset, Entry, QueryTrace
from db.session import get_system_engine, system_session
from engine.mining.agent import MineOutcome
from engine.mining.store import persist_changeset
from engine.mining.validate import Candidate
from engine.pipeline import answer
from llm.client import LLMResult
from profile.service import latest_schema_id

pytestmark = pytest.mark.skipif(latest_schema_id() is None, reason="尚未生成画像快照")


class FakeClient:
    """返回固定 SQL 的假模型（同 tests/test_pipeline.py 的写法）。"""

    def chat(self, messages, **kwargs):  # noqa: ANN001, ANN003
        return LLMResult(
            text="SELECT order_status, COUNT(*) AS c FROM orders GROUP BY order_status",
            model="fake",
            token_in=10,
            token_out=20,
            latency_ms=1,
        )


def _trace_count() -> int:
    with get_system_engine().connect() as c:
        return int(c.execute(text("select count(*) from query_trace")).scalar())


def test_persist_writes_trace() -> None:
    ans = answer(
        "各订单状态有多少订单？",
        client=FakeClient(),
        persist=True,
        channel="test",
        qid="T01",
    )
    with get_system_engine().connect() as c:
        row = c.execute(
            text(
                "select trace_id, channel, qid, exec_ok, row_count, snapshot_id, path "
                "from query_trace where trace_id = :t"
            ),
            {"t": ans.trace_id},
        ).first()
    assert row is not None
    assert row.channel == "test" and row.qid == "T01"
    assert bool(row.exec_ok) is True and row.row_count == len(ans.rows)
    assert row.snapshot_id == ans.snapshot_id


def test_persist_false_writes_nothing() -> None:
    """不留痕是测试的契约：不留，回归才能放心跑。"""
    before = _trace_count()
    ans = answer("各订单状态有多少订单？", client=FakeClient(), persist=False)
    assert ans.trace_id  # id 还是有的（响应体要用），只是不落库
    assert _trace_count() == before


def test_trace_keeps_repairs() -> None:
    """修复动作挂在所属问答的 `repairs` JSON 上（旧版是单独的 repair_log 表）。"""
    from tests.test_pipeline import ScriptedClient  # noqa: PLC0415  复用现成的剧本客户端

    scripted = ScriptedClient(
        "SELECT no_such_column FROM orders",
        "SELECT order_status, COUNT(*) AS c FROM orders GROUP BY order_status",
    )
    ans = answer("各订单状态有多少订单？", client=scripted, persist=True, channel="test")
    assert ans.repair_count >= 1
    with get_system_engine().connect() as c:
        row = c.execute(
            text("select repairs, repair_count from query_trace where trace_id = :t"),
            {"t": ans.trace_id},
        ).first()
    assert row is not None and row.repair_count == ans.repair_count
    repairs = row.repairs if not isinstance(row.repairs, str) else __import__("json").loads(row.repairs)
    assert len(repairs) > 0


def _mine_outcome(marker: str) -> MineOutcome:
    target = "orders.total_amount"
    return MineOutcome(
        candidates=[
            Candidate(
                kind="term", target=target, table="orders", column="total_amount",
                biz_desc=f"挖掘测试 {marker}", confidence=0.9,
            ),
            Candidate(
                kind="synonym", target=target, table="orders", column="total_amount",
                alias=f"测试别名{marker}", confidence=0.8,
            ),
        ],
        tables=["orders"],
        model="fake",
    )


def test_mined_candidates_stay_out_of_lexicon() -> None:
    """落库只写 changeset；条目与别名在审核通过前必须一动不动。"""
    marker = uuid.uuid4().hex[:8]
    target = "orders.total_amount"

    with system_session() as s:
        before_desc = s.execute(select(Entry).filter_by(name=target)).scalar_one().biz_desc
        before_aliases = s.execute(
            select(Alias.alias).where(Alias.alias == f"测试别名{marker}")
        ).scalars().all()
        assert before_aliases == []

    result = persist_changeset(
        f"测试问题 {marker}", "SELECT SUM(total_amount) FROM orders",
        _mine_outcome(marker), operator="pytest",
    )
    cs_id = result["changeset_id"]
    try:
        assert len(result["changes"]) == 2

        with system_session() as s:
            entry = s.execute(select(Entry).filter_by(name=target)).scalar_one()
            assert entry.biz_desc == before_desc, "候选还没审核就不该进条目表"
            aliases = s.execute(
                select(Alias.alias).where(Alias.alias == f"测试别名{marker}")
            ).scalars().all()
            assert aliases == [], "候选别名同样不该进别名表"

            cs = s.get(Changeset, cs_id)
            assert cs.status == "draft" and cs.origin == "mined"
            payload = cs.payload or {}
            assert len(payload["changes"]) == 2
            assert payload["source"]["question"].endswith(marker)
    finally:
        with system_session() as s:
            s.execute(delete(Changeset).where(Changeset.id == cs_id))


def test_empty_mining_is_a_changeset_not_an_error() -> None:
    """模型没挖出东西是正常结果：落一个空批次，让前端能如实说"没有新知识"。"""
    empty = MineOutcome(candidates=[], tables=["orders"], model="fake")
    result = persist_changeset("问", "SELECT 1 FROM orders", empty, operator="pytest")
    try:
        assert result["change_count"] == 0
        assert result["counts"] == {"term": 0, "synonym": 0, "rule": 0}
        with system_session() as s:
            cs = s.get(Changeset, result["changeset_id"])
            assert cs is not None and cs.status == "draft"
    finally:
        with system_session() as s:
            s.execute(delete(Changeset).where(Changeset.id == result["changeset_id"]))
