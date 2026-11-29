"""在线留痕：把一次问答写进 `query_trace`。

三条纪律：

1. **写失败不许影响回答**。留痕是旁路，不是主链路的一环 —— 一次 INSERT 挂掉就
   让用户看不到已经算好的结果，是拿"可观测性"换"可用性"，不划算。所以这里只告警。
2. **一次问答一条**。`trace_id` 唯一索引守着，重试与并发不会写出两条同一 request 的记录。
3. **channel 必须可信**。页面问的是 `api`，脚本是 `cli`，pytest 是 `test`。
   混在一起之后，"这个错是回归跑出来的还是用户真问出来的"就分不清了。

不写 `repairs` 之外的东西：列级细节（哪个修复动作、换了什么值）跟着这一次问答走，
旧版单独建 `repair_log` 表，现在挂在 `repairs` JSON 上 —— 少一张表，少一次 JOIN。
"""

from __future__ import annotations

from typing import Any

from db.models import QueryTrace
from db.session import system_session
from telemetry.logger import get_logger

log = get_logger(__name__)


def write_trace(answer: Any) -> bool:
    """把 `Answer` 落成一条痕迹。返回是否写入成功（失败不抛）。"""
    try:
        with system_session() as s:
            s.add(
                QueryTrace(
                    trace_id=answer.trace_id,
                    question=answer.question,
                    normalized_hash=answer.normalized_hash or None,
                    path=answer.path,
                    snapshot_id=answer.snapshot_id,
                    sql_text=answer.sql,
                    exec_ok=bool(answer.exec_ok),
                    error_type=answer.error_type,
                    error_message=answer.error_message,
                    row_count=len(answer.rows),
                    latency_ms=answer.latency_ms,
                    token_in=answer.token_in,
                    token_out=answer.token_out,
                    hit_entity_ids=list(answer.hit_entity_ids),
                    repair_count=answer.repair_count,
                    repairs=list(answer.repairs) or None,
                    insufficient=bool(answer.insufficient),
                    prompt_chars=answer.prompt_chars,
                    channel=answer.channel,
                    qid=answer.qid,
                )
            )
        return True
    except Exception as exc:  # noqa: BLE001  留痕是旁路，绝不因为写不进去而丢掉回答
        log.warning(
            "留痕写入失败（本次问答结果仍会正常返回）：{}: {}",
            type(exc).__name__,
            exc,
        )
        return False
