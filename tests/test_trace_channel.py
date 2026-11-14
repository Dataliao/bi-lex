"""痕迹来源标记（S11 补）：`channel` / `qid` 的写入与过滤。

为什么值得单独一组测试：
在加这两列之前，"最近运行"里回归题、随手问、pytest 记录搅在一起，
前端只能靠"问题文本是否等于某道题库题"来猜来源 —— 猜错了就把测试记录当成用户行为。

这里守三件事：
1. `write_trace` 的 channel / qid 真的落库了（默认 `api` 不是摆设）
2. 过滤在 SQL 层生效（不是取回来再筛，否则 `limit` 会被测试记录吃满）
3. `has_qid` 能分开回归题与自由提问
"""

from __future__ import annotations

import uuid
from typing import Any, Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from api.main import app
from db.models import QueryTrace
from db.session import system_session
from engine.pipeline import Answer
from engine.trace import recent_traces, write_trace

TAG = "pytest-channel"


def _payload(trace_id: str, **overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "trace_id": trace_id,
        "question": f"{TAG} 各订单状态有多少订单？",
        "path": "generated",
        "snapshot_id": None,
        "sql_text": "SELECT 1",
        "exec_ok": True,
        "error_type": None,
        "row_count": 1,
        "latency_ms": 10,
        "token_in": 1,
        "token_out": 1,
        "hit_entity_ids": None,
        "repair_count": 0,
    }
    base.update(overrides)
    return base


@pytest.fixture()
def trace_ids() -> Iterator[list[str]]:
    """每个测试用独立 trace_id，结束后按 id 精确删除（不碰别人的记录）。"""
    created: list[str] = []
    yield created
    if created:
        with system_session() as s:
            s.execute(delete(QueryTrace).where(QueryTrace.trace_id.in_(created)))


def test_channel_and_qid_are_persisted(trace_ids: list[str]) -> None:
    tid = str(uuid.uuid4())
    trace_ids.append(tid)
    write_trace(**_payload(tid, channel="eval", qid="A01"))

    rows = recent_traces(limit=50, channels=["eval"], has_qid=True)
    hit = next((r for r in rows if r["trace_id"] == tid), None)
    assert hit is not None, "channel=eval 的记录没被查出来"
    assert hit["qid"] == "A01"
    assert hit["channel"] == "eval"


def test_default_channel_is_api(trace_ids: list[str]) -> None:
    """调用方忘了传 channel 时按用户提问处理 —— 比留空更安全，筛选逻辑少一条 NULL 分支。"""
    tid = str(uuid.uuid4())
    trace_ids.append(tid)
    write_trace(**_payload(tid))

    rows = recent_traces(limit=50, channels=["api"])
    assert any(r["trace_id"] == tid for r in rows)


def test_channel_filter_excludes_other_channels(trace_ids: list[str]) -> None:
    tid = str(uuid.uuid4())
    trace_ids.append(tid)
    write_trace(**_payload(tid, channel="test"))

    assert not any(r["trace_id"] == tid for r in recent_traces(limit=50, channels=["api", "eval"]))
    assert any(r["trace_id"] == tid for r in recent_traces(limit=50, channels=["test"]))


def test_has_qid_separates_regression_from_free_question(trace_ids: list[str]) -> None:
    gold = str(uuid.uuid4())
    free = str(uuid.uuid4())
    trace_ids.extend([gold, free])
    write_trace(**_payload(gold, channel="eval", qid="A01"))
    write_trace(**_payload(free, channel="eval", qid=None))

    gold_ids = {r["trace_id"] for r in recent_traces(limit=50, channels=["eval"], has_qid=True)}
    free_ids = {r["trace_id"] for r in recent_traces(limit=50, channels=["eval"], has_qid=False)}
    assert gold in gold_ids and free not in gold_ids
    assert free in free_ids and gold not in free_ids


def test_answer_carries_channel_through_to_dict() -> None:
    """Answer 必须把 channel 带出来，否则 `_persist` 拿不到、落库全是默认值。"""
    ans = Answer(trace_id="t", question="q", sql="", channel="replay", qid="B04")
    assert ans.to_dict()["channel"] == "replay"
    assert ans.to_dict()["qid"] == "B04"


def test_traces_api_accepts_channel_filter(trace_ids: list[str]) -> None:
    tid = str(uuid.uuid4())
    trace_ids.append(tid)
    write_trace(**_payload(tid, channel="test"))

    with TestClient(app) as client:
        hit = client.get("/api/traces", params={"channels": "test", "limit": 50})
        miss = client.get("/api/traces", params={"channels": "api,eval", "limit": 50})

    assert hit.status_code == 200
    assert any(r["trace_id"] == tid for r in hit.json())
    assert not any(r["trace_id"] == tid for r in miss.json())


def test_traces_api_accepts_has_qid(trace_ids: list[str]) -> None:
    tid = str(uuid.uuid4())
    trace_ids.append(tid)
    write_trace(**_payload(tid, channel="eval", qid="E07"))

    with TestClient(app) as client:
        with_qid = client.get("/api/traces", params={"channels": "eval", "has_qid": "true", "limit": 50})
        without_qid = client.get(
            "/api/traces", params={"channels": "eval", "has_qid": "false", "limit": 50}
        )

    assert any(r["trace_id"] == tid for r in with_qid.json())
    assert not any(r["trace_id"] == tid for r in without_qid.json())
