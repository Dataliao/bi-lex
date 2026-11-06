"""大模型访问的**唯一出口**。

规矩（计划 §2.4、S1 验收）：
1. 全仓只有本文件能发起 chat 请求；其他模块一律经过 `LLMClient`。
2. 模型名不写死，来自配置；缺失抛 `ConfigError`（可捕获），不让进程崩。
3. 每次调用记录 token 与耗时 —— 不记 token 的成本分析都是猜的。
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any

import httpx

from config.settings import ConfigError, settings
from telemetry.logger import get_logger

log = get_logger(__name__)

RETRYABLE_STATUS = {408, 409, 429, 500, 502, 503, 504}


@dataclass
class LLMResult:
    text: str
    model: str
    token_in: int = 0
    token_out: int = 0
    latency_ms: int = 0
    attempts: int = 1
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def tokens(self) -> int:
        return self.token_in + self.token_out


class LLMError(RuntimeError):
    """调用失败（已重试）。调用方应按"未生成"处理，不得当作"答错"（C9）。"""


class LLMClient:
    """OpenAI 兼容 chat/completions 客户端。"""

    def __init__(
        self,
        base_url: str | None = None,
        timeout_s: float | None = None,
        max_retries: int | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._api_key, self._model = settings.require_llm()
        self._base_url = (base_url or settings.llm_base_url).rstrip("/")
        self._timeout = timeout_s if timeout_s is not None else settings.llm_timeout_s
        self._retries = max_retries if max_retries is not None else settings.llm_max_retries
        self._transport = transport

    @property
    def model(self) -> str:
        return self._model

    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        json_mode: bool = False,
        thinking_budget: int | None = None,
    ) -> LLMResult:
        budget = settings.llm_thinking_budget if thinking_budget is None else thinking_budget
        payload: dict[str, Any] = {
            "model": self._model,
            "messages": messages,
            "temperature": settings.llm_temperature if temperature is None else temperature,
            "max_tokens": settings.llm_max_tokens if max_tokens is None else max_tokens,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        _apply_thinking(payload, budget)

        url = f"{self._base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

        started = time.perf_counter()
        last_error: str | None = None

        for attempt in range(1, self._retries + 2):
            try:
                with httpx.Client(timeout=self._timeout, transport=self._transport) as client:
                    resp = client.post(url, headers=headers, json=payload)
                if resp.status_code in RETRYABLE_STATUS:
                    last_error = f"HTTP {resp.status_code}: {resp.text[:200]}"
                    log.warning("llm retryable status={} attempt={}", resp.status_code, attempt)
                    self._backoff(attempt)
                    continue
                if resp.status_code >= 400:
                    raise LLMError(f"HTTP {resp.status_code}: {resp.text[:400]}")

                data = resp.json()
                usage = data.get("usage") or {}
                choices = data.get("choices") or [{}]
                content = ((choices[0].get("message") or {}).get("content")) or ""
                result = LLMResult(
                    text=content,
                    model=data.get("model") or self._model,
                    token_in=int(usage.get("prompt_tokens") or 0),
                    token_out=int(usage.get("completion_tokens") or 0),
                    latency_ms=int((time.perf_counter() - started) * 1000),
                    attempts=attempt,
                    raw=data,
                )
                log.info(
                    "llm ok model={} in={} out={} ms={}",
                    result.model, result.token_in, result.token_out, result.latency_ms,
                )
                return result
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_error = f"{type(exc).__name__}: {exc}"
                log.warning("llm transport error attempt={} err={}", attempt, last_error)
                # 超时且还在思考 → 下一次直接关掉思考再试。
                # 硬重试等于"再想 3 分钟"，降级才真的换了一条路（实测 527s → 20s 内）。
                if budget != 0:
                    budget = 0
                    _apply_thinking(payload, 0)
                    log.warning("思考已降级：后续重试关闭 thinking（首次超时 {}）", type(exc).__name__)
                self._backoff(attempt)

        raise LLMError(f"重试 {self._retries} 次仍失败：{last_error}")

    def chat_json(self, messages: list[dict[str, str]], **kwargs: Any) -> tuple[dict[str, Any], LLMResult]:
        """要求 JSON 输出，解析失败抛 LLMError —— 不猜、不兜底成空 dict。"""
        result = self.chat(messages, json_mode=True, **kwargs)
        text = result.text.strip()
        if text.startswith("```"):
            text = text.split("```")[1] if "```" in text[3:] else text[3:]
            text = text.removeprefix("json").strip()
        try:
            return json.loads(text), result
        except json.JSONDecodeError as exc:
            raise LLMError(f"返回不是合法 JSON：{exc}；原文前 200 字：{result.text[:200]}") from exc

    @staticmethod
    def _backoff(attempt: int) -> None:
        time.sleep(min(2.0 ** (attempt - 1), 8.0))


def _apply_thinking(payload: dict[str, Any], budget: int | None) -> None:
    """把思考预算翻译成服务端参数。

    - `None` → 不传，用模型默认（思考型模型默认开思考，且思考 token 不受 max_tokens 约束）
    - `0`    → `enable_thinking=False`
    - `>0`   → `thinking_budget=N`
    """
    payload.pop("enable_thinking", None)
    payload.pop("thinking_budget", None)
    if budget is None:
        return
    if budget <= 0:
        payload["enable_thinking"] = False
    else:
        payload["thinking_budget"] = budget


def get_llm() -> LLMClient:
    return LLMClient()


__all__ = ["LLMClient", "LLMResult", "LLMError", "ConfigError", "get_llm"]
