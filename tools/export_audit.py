"""导出审计/巡检报表（S9 ⑤）。

优先写 `.xlsx`（装了 openpyxl 时），否则退化成 `.csv` —— **不因为缺一个可选依赖就导不出**。
列头固定，方便直接贴进论文附录或让业务方在 Excel 里筛。
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from engine.audit import recent_audits
from engine.patrol import due_report, review_queue
from telemetry.logger import get_logger

log = get_logger(__name__)

COLUMNS: dict[str, list[str]] = {
    "audits": ["id", "at", "actor", "action", "target", "payload"],
    "queue": ["entity_id", "name", "status", "hits", "bad", "rate", "last_verified_at", "next_due", "queued_at"],
    "due": ["entity_id", "name", "status", "verified_at", "next_due", "days_overdue", "valid_to", "expired"],
    "traces": ["trace_id", "question", "exec_ok", "error_type", "repair_count", "created_at"],
}


def _rows(kind: str, limit: int) -> list[dict[str, Any]]:
    if kind == "audits":
        return recent_audits(limit=limit)
    if kind == "queue":
        return review_queue()
    if kind == "due":
        return due_report()
    if kind == "traces":
        from engine.trace import recent_traces

        return recent_traces(limit=limit)
    raise ValueError(f"未知导出类型：{kind}")


def _flatten(value: Any) -> Any:
    if isinstance(value, (dict, list)):
        import json

        return json.dumps(value, ensure_ascii=False)
    return value


def export(out: str | Path, *, kind: str = "audits", limit: int = 1000) -> Path:
    base = Path(out)
    base.parent.mkdir(parents=True, exist_ok=True)
    rows = _rows(kind, limit)
    columns = COLUMNS[kind]

    try:
        from openpyxl import Workbook
    except ImportError:
        path = base.with_suffix(".csv")
        with path.open("w", encoding="utf-8-sig", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=columns, extrasaction="ignore")
            writer.writeheader()
            for row in rows:
                writer.writerow({k: _flatten(row.get(k)) for k in columns})
        log.info("导出 CSV（未装 openpyxl）：{} 行 → {}", len(rows), path)
        return path

    path = base.with_suffix(".xlsx")
    wb = Workbook()
    ws = wb.active
    ws.title = kind
    ws.append(columns)
    for row in rows:
        ws.append([_flatten(row.get(k)) for k in columns])
    ws.freeze_panes = "A2"
    for idx, name in enumerate(columns, start=1):
        ws.column_dimensions[ws.cell(row=1, column=idx).column_letter].width = max(12, min(48, len(name) * 2 + 10))
    wb.save(path)
    log.info("导出 XLSX：{} 行 → {}", len(rows), path)
    return path
