"""S1 验收③：全仓不得硬编码模型名。

只扫运行时代码（不含 tests/ 与 legacy/），因为测试里出现模型名是为了断言它不存在。
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ["config", "llm", "db", "profile", "lexicon", "engine", "api", "telemetry", "tools"]

# 常见厂商与模型族的关键词。命中即视为硬编码嫌疑（配置里的 env 名不算）。
MODEL_HINTS = re.compile(
    r"(qwen|text-embedding|gpt-4|gpt-3|claude|deepseek|gemini|llama|glm-|ernie|moonshot)",
    re.IGNORECASE,
)

# 允许出现的位置：只允许在注释/文档里提到"模型名来自配置"，因此白名单按行匹配。
ALLOW_SUBSTRINGS = ("LLM_MODEL", "EMBEDDING_MODEL", "模型名")


def _files() -> list[Path]:
    out: list[Path] = []
    for pkg in PACKAGES:
        base = ROOT / pkg
        if base.exists():
            out.extend(p for p in base.rglob("*.py") if "__pycache__" not in p.parts)
    return out


def test_no_hardcoded_model_names() -> None:
    offenders: list[str] = []
    for path in _files():
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if not MODEL_HINTS.search(line):
                continue
            if any(tok in line for tok in ALLOW_SUBSTRINGS):
                continue
            offenders.append(f"{path.relative_to(ROOT)}:{lineno}: {line.strip()}")
    assert not offenders, "发现硬编码模型名：\n" + "\n".join(offenders)


def test_no_hardcoded_credentials() -> None:
    """口令/密钥必须来自 env。用特征匹配而不是逐个字段名。

    占位符（`"<encrypted-at-rest>"` 这类尖括号文本）不算凭证 —— 否则真凭证
    会跟占位符一起被这条断言的习惯性豁免掩盖掉。
    """
    pattern = re.compile(
        r"(api[_-]?key|password|passwd|secret)\s*=\s*['\"]([^'\"]{6,})['\"]", re.IGNORECASE
    )
    offenders: list[str] = []
    for path in _files():
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if "get_secret_value" in line or "SecretStr" in line:
                continue
            m = pattern.search(line)
            if not m:
                continue
            value = m.group(2)
            if value.startswith("<") or value in {"", "changeme"}:
                continue
            offenders.append(f"{path.relative_to(ROOT)}:{lineno}: {line.strip()[:80]}")
    assert not offenders, "疑似硬编码凭证：\n" + "\n".join(offenders)
