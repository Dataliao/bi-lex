"""执行：只读连接 + 语句超时 + 行数上限。

失败必须被**分类**并留痕（C7）：5 类错误各有后续处理，
把"没跑通"和"跑通了但答错"混成一类是旧系统最大的观测缺陷。
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, ProgrammingError, SQLAlchemyError

from config.settings import settings
from db.session import readonly_business_conn
from telemetry.logger import get_logger

log = get_logger(__name__)

ERROR_TYPES = (
    "syntax_error",      # 1064 语法
    "unknown_column",    # 1054 列不存在
    "unknown_table",     # 1146 表不存在
    "ambiguous_column",  # 1052 列歧义
    "group_by_error",    # 1055 ONLY_FULL_GROUP_BY
    "timeout",
    "permission",
    "empty_result",
    "other",
)


@dataclass
class ExecResult:
    ok: bool
    rows: list[list[Any]] = field(default_factory=list)
    columns: list[str] = field(default_factory=list)
    row_count: int = 0
    latency_ms: int = 0
    error_type: str | None = None
    error_message: str | None = None


def classify(exc: BaseException) -> str:
    msg = str(exc)
    for code, label in (
        ("1064", "syntax_error"),
        ("1054", "unknown_column"),
        ("1146", "unknown_table"),
        ("1052", "ambiguous_column"),
        ("1055", "group_by_error"),
        ("3024", "timeout"),
        ("1205", "timeout"),
        ("1213", "timeout"),
    ):
        if code in msg:
            return label
    low = msg.lower()
    if "timeout" in low or "max_execution_time" in low:
        return "timeout"
    if "denied" in low or "privilege" in low:
        return "permission"
    return "other"


def execute(sql: str) -> ExecResult:
    started = time.perf_counter()
    try:
        with readonly_business_conn() as conn:
            # 第 3 层：服务端超时。注意它对纯计算语句（如 SLEEP）不生效 —— 所以还必须有语句白名单。
            conn.exec_driver_sql(f"SET SESSION max_execution_time = {int(settings.statement_timeout_ms)}")
            result = conn.execute(text(sql))
            columns = list(result.keys())
            rows = [list(r) for r in result.fetchmany(settings.max_rows)]
    except (ProgrammingError, DBAPIError, SQLAlchemyError) as exc:
        latency = int((time.perf_counter() - started) * 1000)
        etype = classify(exc)
        log.warning("执行失败 [{}] {} ms：{}", etype, latency, str(exc)[:200])
        return ExecResult(
            ok=False, latency_ms=latency, error_type=etype, error_message=str(exc)[:800]
        )
    except Exception as exc:  # noqa: BLE001 连接层异常也要分类，不能炸穿调用方
        latency = int((time.perf_counter() - started) * 1000)
        return ExecResult(
            ok=False, latency_ms=latency, error_type="other", error_message=f"{type(exc).__name__}: {exc}"[:800]
        )

    latency = int((time.perf_counter() - started) * 1000)
    if not rows:
        return ExecResult(
            ok=True, rows=[], columns=columns, row_count=0, latency_ms=latency,
            error_type="empty_result",
        )
    return ExecResult(ok=True, rows=rows, columns=columns, row_count=len(rows), latency_ms=latency)
