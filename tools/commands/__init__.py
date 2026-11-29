"""命令行子命令（每个领域一个模块）。

各模块统一暴露 `register(sub)`，由 `cli.py` 一次装齐：

    source.py         连通性与身份自检
    profile.py        画像采集
    lexicon.py        词典构建 / 放行 / 发布
    query.py          单题问答
    deterministic.py  已确认 SQL 的登记（确定性命中路径）
    verify.py         结构自检（零 token）

演化（信号 / 变更集 / 回放 / 签署）与痕迹审计两组命令已随系统表精简下线。

新增命令：在本包建文件 + 在 `COMMANDS` 里加一行，`cli.py` 不用改。
"""

from __future__ import annotations

from tools.commands import (
    deterministic,
    lexicon,
    profile,
    query,
    source,
    verify,
)

COMMANDS = (
    source,
    profile,
    lexicon,
    query,
    deterministic,
    verify,
)

__all__ = ["COMMANDS"]
