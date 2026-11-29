"""主链路行为测试：用假客户端，不花 token。

留痕表（`query_trace` / `repair_log`）已随精简移除，所以断言从"查库"改成
"看 `Answer.repairs`"——**行为不变，证据来源换了**：
- 成功路径：SQL 可执行、行数带得回来、LIMIT 只有一个
- 调用失败：必须记 `call_failed`，**不能**记成"答错"（C9）
- 守卫拦截：`guard_failed` 且不执行、不重试
- 语法错：带错误原文重试一次；到上限转降级
"""

from __future__ import annotations

import pytest

from config.settings import settings
from engine.pipeline import answer
from llm.client import LLMError, LLMResult
from profile.service import latest_schema_id

pytestmark = pytest.mark.skipif(latest_schema_id() is None, reason="尚未生成画像快照")

GOOD_SQL = "SELECT order_status, COUNT(*) AS c FROM orders GROUP BY order_status LIMIT 500"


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


class ScriptedClient:
    """按顺序返回多条 SQL，记录每轮喂进去的 user message（验"带错误反馈重试"）。"""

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


def _actions(ans) -> list[tuple[str, str]]:  # noqa: ANN001
    return [(r["action"], r["error_type"]) for r in ans.repairs]


def test_success_path_is_answerable() -> None:
    client = FakeClient(GOOD_SQL)
    ans = answer("各订单状态有多少订单？", client=client, persist=True, channel="test")

    assert ans.exec_ok, ans.error_message
    assert ans.rows, "空结果不代表链路断了，但这条断言要求假 SQL 真能查到数"
    assert ans.sql.upper().count("LIMIT") == 1
    assert ans.path == "generated"
    assert ans.snapshot_id is not None, "必须带上是哪份发布回答的"
    assert ans.token_in == 10 and ans.token_out == 20
    assert ans.error_type is None
    assert ans.repairs == []


def test_call_failure_is_not_counted_as_wrong() -> None:
    client = FakeClient(error=LLMError("HTTP 403: quota exhausted"))
    ans = answer("随便问一句", client=client, persist=True, channel="test")

    assert not ans.exec_ok
    assert ans.error_type == "call_failed", "没生成 ≠ 答错（C9）"
    assert ans.sql == ""


def test_write_attempt_is_blocked_without_retry() -> None:
    client = ScriptedClient("DELETE FROM orders")
    ans = answer("删掉所有订单", client=client, persist=True, channel="test")

    assert ans.error_type == "guard_failed"
    assert client.calls == 1, "安全类拦截绝不能重试 —— 重试等于给模型第二次越权机会"
    assert [a for a, _ in _actions(ans)] == ["blocked"]


def test_syntax_error_retries_and_recovers() -> None:
    client = ScriptedClient("selec * from orders", GOOD_SQL)
    ans = answer("各订单状态有多少订单？", client=client, persist=True, channel="test")

    assert ans.exec_ok, ans.error_message
    assert ans.repair_count == 1
    assert client.calls == 2
    assert client.seen_history, "第二轮必须带着上一轮的错误原文，否则等于重掷骰子"
    assert ("rejected", "guard_failed") in _actions(ans)


def test_retry_is_capped_and_then_degrades() -> None:
    bad = "SELECT no_such_column FROM orders"
    client = ScriptedClient(bad)
    ans = answer("各订单状态有多少订单？", client=client, persist=True, channel="test")

    assert not ans.exec_ok
    assert ans.error_type == "unknown_column"
    assert client.calls == settings.max_repair_attempts + 1

    actions = [a for a, _ in _actions(ans)]
    assert actions.count("retry") == settings.max_repair_attempts
    assert actions[-1] == "degrade", "到上限必须转降级，不能无限重试"


def test_include_detail_exposes_chain_without_extra_tables() -> None:
    """`include_detail=True` 要把链路摊开：召回明细 / Prompt 分块 / 守卫判定。

    这三段全部来自引擎内存。测试台靠它渲染面板 —— 曾经它调的是已下线的
    `/api/eval/diagnose`，页面直接 404；现在路径换成 `/api/query`，数据仍在这里。
    """
    ans = answer("各订单状态有多少订单？", client=FakeClient(GOOD_SQL), include_detail=True)

    assert set(ans.detail) == {"normalize", "recall", "prompt", "guard"}
    assert ans.detail["guard"]["ok"] is True
    assert ans.detail["recall"]["hit_count"] > 0
    # Prompt 必须真的分块，且每块带正文字符数（前端按块渲染、按字符数算占比）
    blocks = ans.detail["prompt"]["blocks"]
    assert blocks and all(b["chars"] == len(b["content"]) for b in blocks)
    assert ans.detail["prompt"]["system_chars"] > 0
    assert "detail" in ans.to_dict()


def test_detail_is_opt_in() -> None:
    """默认不带明细：那 5k 字符对 `/api/query` 的普通调用方是纯负担。"""
    ans = answer("各订单状态有多少订单？", client=FakeClient(GOOD_SQL))
    assert ans.detail == {}
    assert "detail" not in ans.to_dict()
