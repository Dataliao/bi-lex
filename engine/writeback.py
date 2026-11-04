"""在线写回：S2 只留桩。

这条链路的开通是 S8 的事，而且必须「先回放、再写入」——
先让系统在离线把候选改动的效果证明出来，再允许它改在线词典。
S2 阶段任何"看起来能学点东西"的自动写入都不做。
"""

from __future__ import annotations

from typing import Any

from telemetry.logger import get_logger

log = get_logger(__name__)


def propose(question: str, trace_id: str, signals: dict[str, Any]) -> None:
    """记录"这里将来会产出候选改动"，不产生任何写入。"""
    log.debug("writeback stub: trace={} signals={}", trace_id, sorted(signals))
