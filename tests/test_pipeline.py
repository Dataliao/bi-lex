"""主链路留痕测试：用假客户端，不花 token。

验的是"痕迹不丢"，不是"答得准"：
- 成功路径：SQL 进 trace，行数进 trace
- 调用失败：必须记 `call_failed`，**不能**记成"答错"（C9）
- 守卫拦截：必须记 `guard_failed`，且不执行
"""

from __future__ import annotations

import pytest

from config.settings import settings
from db.models import QueryTrace, RepairLog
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
    ans = answer("各订单状态有多少订单？", client=client, persist=True, channel="test")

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
    ans = answer("随便问一句", client=client, persist=True, channel="test")

    assert not ans.exec_ok
    assert ans.error_type == "call_failed"
    assert ans.rows == []

    row = _trace(ans.trace_id)
    assert row is not None and row.error_type == "call_failed"


def test_guard_failure_blocks_execution() -> None:
    client = FakeClient("DELETE FROM orders")
    ans = answer("删掉所有订单", client=client, persist=True, channel="test")

    assert not ans.exec_ok
    assert ans.error_type == "guard_failed"
    row = _trace(ans.trace_id)
    assert row is not None and row.error_type == "guard_failed"


def test_insufficient_info_is_reported_not_guessed() -> None:
    client = FakeClient("-- INSUFFICIENT_INFO: 缺少时间范围")
    ans = answer("最近卖得怎么样", client=client, persist=True, channel="test")

    assert ans.insufficient
    assert ans.sql == ""
    assert not ans.exec_ok


def test_same_question_same_normalized_sql() -> None:
    sql = "SELECT order_status, COUNT(*) AS c FROM orders GROUP BY order_status"
    a = answer("各订单状态有多少订单？", client=FakeClient(sql), persist=False)
    b = answer("各订单状态有多少订单？", client=FakeClient(sql.replace(" ", "  ")), persist=False)
    assert a.sql == b.sql, "归一化后应当一致，否则无法判断回归是否真退化"


# --------------------------------------------------------------------------
# S7 修复回路：用"脚本化假客户端"驱动，不花 token
# --------------------------------------------------------------------------
class ScriptedClient:
    """按顺序吐出预设 SQL，用来制造"第一轮错、第二轮对"的真实序列。"""

    def __init__(self, *texts: str) -> None:
        self._texts = list(texts)
        self.calls = 0
        self.seen_history: list[str] = []

    def chat(self, messages, **kwargs):  # noqa: ANN001, ANN003
        self.calls += 1
        user = messages[-1]["content"]
        if "上一轮的错误反馈" in user:
            self.seen_history.append(user)
        text = self._texts[min(self.calls - 1, len(self._texts) - 1)]
        return LLMResult(text=text, model="fake", token_in=10, token_out=20, latency_ms=1)


def _repairs(trace_id: str) -> list[RepairLog]:
    with system_session() as s:
        return (
            s.query(RepairLog).filter_by(trace_id=trace_id).order_by(RepairLog.attempt).all()
        )


GOOD_SQL = "SELECT order_status, COUNT(*) AS c FROM orders GROUP BY order_status LIMIT 500"


def test_syntax_error_retries_and_recovers() -> None:
    client = ScriptedClient("selec * from orders", GOOD_SQL)
    ans = answer("各订单状态有多少订单？", client=client, persist=True, channel="test")

    assert ans.exec_ok, ans.error_message
    assert ans.repair_count == 1
    assert client.calls == 2
    assert client.seen_history, "第二轮必须带着上一轮的错误原文，否则等于重掷骰子"

    actions = [(r.action, r.error_type) for r in _repairs(ans.trace_id)]
    assert ("rejected", "guard_failed") in actions


def test_retry_is_capped_and_then_degrades() -> None:
    bad = "SELECT no_such_column FROM orders"
    client = ScriptedClient(bad)
    ans = answer("各订单状态有多少订单？", client=client, persist=True, channel="test")

    assert not ans.exec_ok
    assert ans.error_type == "unknown_column"
    assert client.calls == settings.max_repair_attempts + 1

    actions = [r.action for r in _repairs(ans.trace_id)]
    assert actions.count("retry") == settings.max_repair_attempts
    assert actions[-1] == "degrade", "到上限必须转降级，不能无限重试"


def test_write_attempt_is_blocked_without_retry() -> None:
    client = ScriptedClient("DELETE FROM orders")
    ans = answer("删掉所有订单", client=client, persist=True, channel="test")

    assert ans.error_type == "guard_failed"
    assert client.calls == 1, "安全类拦截绝不能重试 —— 重试等于给模型第二次越权机会"
    assert [r.action for r in _repairs(ans.trace_id)] == ["blocked"]
