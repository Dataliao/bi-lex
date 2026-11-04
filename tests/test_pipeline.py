"""主链路留痕测试：用假客户端，不花 token。

验的是"痕迹不丢"，不是"答得准"：
- 成功路径：SQL 进 trace，行数进 trace
- 调用失败：必须记 `call_failed`，**不能**记成"答错"（C9）
- 守卫拦截：必须记 `guard_failed`，且不执行
"""

from __future__ import annotations

import pytest

from db.models import QueryTrace
from db.session import system_session
from engine.pipeline import answer
from llm.client import LLMError, LLMResult
from profile.service import latest_schema_id

pytestmark = pytest.mark.skipif(latest_schema_id() is None, reason="尚未生成画像快照")


class FakeClient:
    def __init__(self, text: str = "", error: Exception | None = None) -> None:
        self._text = text
        self._error = error
        self.calls = 0

    def chat(self, messages, **kwargs):  # noqa: ANN001, ANN003
        self.calls += 1
        if self._error:
            raise self._error
        return LLMResult(text=self._text, model="fake", token_in=10, token_out=20, latency_ms=1)


def _trace(trace_id: str) -> QueryTrace | None:
    with system_session() as s:
        return s.query(QueryTrace).filter_by(trace_id=trace_id).one_or_none()


def test_success_path_writes_full_trace() -> None:
    client = FakeClient("SELECT order_status, COUNT(*) AS c FROM orders GROUP BY order_status LIMIT 500")
    ans = answer("各订单状态有多少订单？", client=client, persist=True)

    assert ans.exec_ok, ans.error_message
    assert ans.rows, "空结果不代表链路断了，但这条断言要求假 SQL 真能查到数"
    assert ans.sql.upper().count("LIMIT") == 1

    row = _trace(ans.trace_id)
    assert row is not None
    assert row.exec_ok is True
    assert row.row_count == len(ans.rows)
    assert row.snapshot_id == ans.snapshot_id
    assert row.token_in == 10 and row.token_out == 20
    assert row.error_type is None


def test_call_failure_is_not_counted_as_wrong() -> None:
    client = FakeClient(error=LLMError("HTTP 403: quota exhausted"))
    ans = answer("随便问一句", client=client, persist=True)

    assert not ans.exec_ok
    assert ans.error_type == "call_failed"
    assert ans.rows == []

    row = _trace(ans.trace_id)
    assert row is not None and row.error_type == "call_failed"


def test_guard_failure_blocks_execution() -> None:
    client = FakeClient("DELETE FROM orders")
    ans = answer("删掉所有订单", client=client, persist=True)

    assert not ans.exec_ok
    assert ans.error_type == "guard_failed"
    row = _trace(ans.trace_id)
    assert row is not None and row.error_type == "guard_failed"


def test_insufficient_info_is_reported_not_guessed() -> None:
    client = FakeClient("-- INSUFFICIENT_INFO: 缺少时间范围")
    ans = answer("最近卖得怎么样", client=client, persist=True)

    assert ans.insufficient
    assert ans.sql == ""
    assert not ans.exec_ok


def test_same_question_same_normalized_sql() -> None:
    sql = "SELECT order_status, COUNT(*) AS c FROM orders GROUP BY order_status"
    a = answer("各订单状态有多少订单？", client=FakeClient(sql), persist=False)
    b = answer("各订单状态有多少订单？", client=FakeClient(sql.replace(" ", "  ")), persist=False)
    assert a.sql == b.sql, "归一化后应当一致，否则无法判断回归是否真退化"
