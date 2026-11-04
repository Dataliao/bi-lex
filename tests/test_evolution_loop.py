"""S8 闭环集成测试：轨迹 → 候选 → 回放 → 签署 → 新快照 → 回滚。

用 `PromptAwareClient` 代替真模型：**判据是真的、overlay 是真的、快照切换是真的**，
只有"大模型"这一环是测试替身。这样整条闭环可以在零 token 下反复验证，
而不会出现"为了让测试变绿去伪造 verdict"的情况。

替身的行为设定得刚好能触发 accept：
- Prompt 里出现新别名「包邮区」→ 吐**金标准 SQL**（答对）
- 没出现 → 吐 `SELECT 1`（能执行，但结果对不上）
于是 base 全错、overlay 全对，`judge()` 自己会给出 accept —— 判据没有被绕过。
"""

from __future__ import annotations

import pytest

from db.models import GoldQuestion, LexAlias, LexEntity, LexChangeset, ReplayItem, ReplayRun
from db.session import system_session
from engine.evolution import changeset as cs_mod
from engine.evolution.overlay import Change
from engine.evolution.signals import Proposal
from engine.pipeline import answer
from lexicon.store import build_snapshot, current_snapshot_id, load_snapshot
from llm.client import LLMResult

ALIAS = "包邮区"
TARGET = "addresses.region=华东"
# 描述变更是"一定看得见"的：条目被召回后 `biz_desc` 会进【字段说明】。
# 别名则只有当问题里出现它才会进 Prompt —— 34 题里没有一道含「包邮区」，
# 所以闭环的可观测触发点选描述，别名的落库/回滚单独断言。
DESC_ENTITY = "orders.order_status"
DESC_MARKER = "交易状态"


class PromptAwareClient:
    """按 Prompt 里是否出现新别名决定吐哪条 SQL。"""

    def __init__(self, mapping: dict[str, str]) -> None:
        self.mapping = mapping
        self.calls = 0

    WRONG = "SELECT 1 AS placeholder"

    def chat(self, messages, **kwargs):  # noqa: ANN001, ANN003
        self.calls += 1
        prompt = messages[-1]["content"]
        for question, sql in self.mapping.items():
            if question in prompt:
                text = sql if DESC_MARKER in prompt else self.WRONG
                return LLMResult(text=text, model="fake", token_in=1, token_out=1, latency_ms=1)
        return LLMResult(text=self.WRONG, model="fake", token_in=1, token_out=1, latency_ms=1)


def _status_questions() -> dict[str, str]:
    with system_session() as s:
        rows = s.execute(
            GoldQuestion.__table__.select().where(GoldQuestion.enabled.is_(True))
        ).all()
    return {r.question: r.gold_sql for r in rows}


def _cleanup() -> None:
    with system_session() as s:
        for row in s.query(LexAlias).filter_by(alias=ALIAS).all():
            s.delete(row)


@pytest.fixture()
def sandbox():
    """保证测试前后线上快照一致：测试自己回滚，这里只做最后兜底。"""
    base_id = current_snapshot_id()
    yield base_id
    _cleanup()
    if current_snapshot_id() != base_id:
        build_snapshot(created_by="test-restore", note="测试兜底恢复")


def test_full_loop_propose_replay_sign_rollback(sandbox) -> None:
    base_id = sandbox
    base = load_snapshot(base_id)
    assert base is not None

    # ① 候选：一条别名 + 一条描述修订（都只写 candidate / 只进变更集）
    proposal = Proposal(
        op="add_alias", entity_type="value", name=TARGET, alias=ALIAS, score=1.0,
        reason="explicit_correction：用户说「包邮区」，库中是「华东」",
    )
    desc_change = Change(
        op="update_desc", entity_type="term", name=DESC_ENTITY,
        payload={"biz_desc": f"订单{ DESC_MARKER }：待付款/已付款/已发货/已完成/已取消/已退款"},
        reason="回放用构造变更：把口径写清楚",
    )
    cs_id = cs_mod.create("测试闭环：别名 + 描述", [proposal.to_change(), desc_change])
    cs = cs_mod.load(cs_id)
    assert cs.status == "draft" and cs.verdict is None

    # ② 候选落库后**不进快照**（验收④：候选不直通）
    from engine.evolution.signals import write_candidates

    write_candidates([proposal])
    after_candidate = load_snapshot(base_id)
    region_item = next(i for i in after_candidate.values if i["name"] == TARGET)
    assert ALIAS not in region_item["aliases"], "候选别名不能出现在线上快照里"

    # ③ 定向回放：base 与 overlay 各跑一遍
    client = PromptAwareClient(_status_questions())
    outcome = cs_mod.replay(cs_id, client=client, limit=2)
    assert outcome.total >= 1, "子集不该为空（按列名兜底后 region 有关联题）"
    assert outcome.verdict == "accept", outcome.detail
    assert outcome.detail["improved"], "应当有题从错变对"

    # ④ 签署 → 新快照 + 指针切换
    result = cs_mod.sign(cs_id, operator="test")
    new_id = result["snapshot_id"]
    assert new_id != base_id
    signed = load_snapshot(new_id)
    assert signed is not None
    item = next(i for i in signed.values if i["name"] == TARGET)
    assert ALIAS in item["aliases"], "签署后别名必须进快照"
    term = next(i for i in signed.terms if i["name"] == DESC_ENTITY)
    assert DESC_MARKER in (term["biz_desc"] or ""), "签署后描述必须进快照"

    # ⑤ 回滚 → 指针回退（内容寻址，回到的就是基线快照）
    rb = cs_mod.rollback(cs_id, operator="test")
    assert rb["snapshot_id"] == base_id, "回滚后指针必须回到基线快照"
    restored = load_snapshot(base_id)
    assert ALIAS not in next(i for i in restored.values if i["name"] == TARGET)["aliases"]
    restored_term = next(i for i in restored.terms if i["name"] == DESC_ENTITY)
    assert DESC_MARKER not in (restored_term["biz_desc"] or ""), "回滚后描述必须复原"

    # ⑥ 补偿变更集存在，历史没有被删
    with system_session() as s:
        comp = s.get(LexChangeset, rb["compensation_changeset_id"])
        assert comp is not None and comp.payload["rollback_of"] == cs_id


def test_signed_changeset_cannot_be_signed_twice(sandbox) -> None:
    cs_id = cs_mod.create("测试：重复签署", [
        Change(op="update_desc", entity_type="term", name=DESC_ENTITY,
               payload={"biz_desc": f"订单{DESC_MARKER}"})
    ])
    cs_mod.replay(cs_id, client=PromptAwareClient(_status_questions()), limit=2)
    cs_mod.sign(cs_id, operator="test")
    with pytest.raises(cs_mod.ChangesetError):
        cs_mod.sign(cs_id, operator="test")
    cs_mod.rollback(cs_id, operator="test")


def test_replay_items_are_persisted(sandbox) -> None:
    cs_id = cs_mod.create("测试：回放留档", [
        Change(op="update_desc", entity_type="term", name=DESC_ENTITY,
               payload={"biz_desc": f"订单{DESC_MARKER}"})
    ])
    outcome = cs_mod.replay(cs_id, client=PromptAwareClient(_status_questions()), limit=2)
    with system_session() as s:
        run = s.get(ReplayRun, outcome.run_id)
        assert run is not None and run.changeset_id == cs_id
        items = s.query(ReplayItem).filter_by(replay_run_id=run.id).all()
        assert len(items) == outcome.total
        assert all(i.verdict_before and i.verdict_after for i in items)


def test_replay_is_reproducible(sandbox) -> None:
    """同一变更集连跑两次，逐题结论必须一致（验收①）。

    这条守的是"回放偷偷改了状态"：只要第一次回放往库里写了什么（哪怕只是个别名），
    第二次就会看到不同的上下文，结论就会飘。
    """
    cs_id = cs_mod.create("测试：回放可复现", [
        Change(op="update_desc", entity_type="term", name=DESC_ENTITY,
               payload={"biz_desc": f"订单{DESC_MARKER}"})
    ])
    first = cs_mod.replay(cs_id, client=PromptAwareClient(_status_questions()), limit=2)
    second = cs_mod.replay(cs_id, client=PromptAwareClient(_status_questions()), limit=2)

    assert first.verdict == second.verdict
    assert first.before == second.before
    assert first.after == second.after
    assert first.run_id != second.run_id, "两次回放各自留档，不能覆盖"
