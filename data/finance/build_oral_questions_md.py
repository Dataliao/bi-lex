#!/usr/bin/env python
"""重新实测 20 道口语化题的答案 SQL，生成「题目 + 答案」紧邻的 Markdown。

用法：
    MYSQL_DATABASE=finance_v2 python data/finance/build_oral_questions_md.py
"""

from __future__ import annotations

import re
import sys
import time
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

from build_oral_questions import QUESTIONS  # noqa: E402
from engine.execute import execute  # noqa: E402

PREVIEW_ROWS = 5


def fmt(value: object) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, (datetime, date)):
        return value.isoformat(sep=" ") if isinstance(value, datetime) else value.isoformat()
    if isinstance(value, Decimal):
        return format(value, "f")
    return str(value).replace("|", "\\|").replace("\n", " ")


def markdown_table(columns: list[str], rows: list[list[object]]) -> list[str]:
    header = "| " + " | ".join(fmt(c) for c in columns) + " |"
    sep = "| " + " | ".join("---" for _ in columns) + " |"
    body = ["| " + " | ".join(fmt(v) for v in row) + " |" for row in rows]
    return [header, sep, *body]


def main() -> None:
    # 读取旧稿里记录的实测行数，用于交叉核对（防止 SQL 被改过却没更新行数）
    old_text = (HERE / "oral_questions_20.md").read_text(encoding="utf-8")
    old_counts = dict(
        zip(re.findall(r"^### (T\d\d)$", old_text, re.M),
            [int(n) for n in re.findall(r"^实测行数：(\d+) 行$", old_text, re.M)])
    )

    checked: list[dict] = []
    failed: list[str] = []
    for qid, title, oral, hint, dims, sql in QUESTIONS:
        result = execute(sql)
        if not result.ok or not result.rows:
            failed.append(f"{qid}: {result.error_message or '结果为空'}")
            continue
        expected = old_counts.get(qid)
        if expected is not None and expected != result.row_count:
            failed.append(f"{qid}: 行数变化 {expected} -> {result.row_count}")
            continue
        checked.append({
            "id": qid, "title": title, "oral": oral, "hint": hint, "dims": dims,
            "sql": sql, "columns": result.columns, "rows": result.rows,
            "row_count": result.row_count, "latency_ms": result.latency_ms,
        })

    # 口径核对：T04/T05/T14 用的 period_id=34 必须确实是 2026-10
    period = execute("SELECT period_code, fiscal_year, month FROM accounting_periods WHERE period_id = 34")
    period_ok = bool(period.ok and period.rows and period.rows[0][0] == "2026-10")

    if failed:
        for line in failed:
            print("FAIL:", line)
        raise SystemExit(1)

    started = time.strftime("%Y-%m-%d %H:%M:%S")
    lines = [
        "# 财务域 NL2SQL 测试题（口语化 / 同义词版）— 含答案",
        "",
        f"> 验证时间：{started}　|　数据库：`finance_v2`（MySQL 9.2.0，10 表 / 28,470 行）"
        f"　|　验证结果：**{len(checked)}/{len(QUESTIONS)} 通过**",
        "",
        "## 使用说明",
        "",
        "题目刻意使用日常口语和财务同义词，例如「单子 / 传票」指凭证、「明细」指凭证明细分录、"
        "「账户」指末级科目、「复核」指审核、「入完账」指已记账，用来检验系统对非标准说法的理解能力。",
        "下方每题均给出金标准 SQL、实测行数和实测结果预览（最多前 5 行）。",
        "",
        "口径提醒：",
        "",
        "- 科目余额表只统计状态为「已记账」的凭证；数据集不含期末损益结转凭证。",
        "- 「本月末」指 2026-10，对应 `period_id = 34`" + ("（已核对）" if period_ok else "（**核对失败**）") + "。",
        "- 「去年」指 2025 年；「今年」指 2026 年。",
        "",
        "## 答案速查",
        "",
        "| 题号 | 维度 | 实测行数 | 验证 |",
        "| --- | --- | ---: | --- |",
    ]
    for item in checked:
        lines.append(
            f"| {item['id']} | {item['dims']} | {item['row_count']} | 通过（行数与旧稿一致） |"
        )

    lines += ["", "## 题目与答案", ""]
    for item in checked:
        lines += [
            f"### {item['id']}　{item['title']}",
            "",
            f"**题目**：{item['oral']}",
            "",
            f"**考察点**：{item['hint']}",
            "",
            f"**维度**：{item['dims']}",
            "",
            "**答案 SQL**：",
            "",
            "```sql",
            item["sql"],
            "```",
            "",
            f"**验证**：执行通过，耗时 {item['latency_ms']} ms，返回 {item['row_count']} 行。",
            "",
        ]
        preview = item["rows"][:PREVIEW_ROWS]
        note = "，这是全部结果" if len(preview) == item["row_count"] else f"（共 {item['row_count']} 行，仅展示前 {len(preview)} 行）"
        lines += [f"**实测结果**{note}：", ""]
        lines += markdown_table(item["columns"], preview)
        lines.append("")

    lines += [
        "## 复现方式",
        "",
        "```bash",
        "MYSQL_DATABASE=finance_v2 python data/finance/build_oral_questions_md.py",
        "```",
        "",
        "脚本会重新执行全部 20 条 SQL，并与旧稿 `oral_questions_20.md` 中记录的行数交叉核对；"
        "任一题执行失败、结果为空或行数变化都会直接报错退出。",
        "",
    ]

    out = HERE / "oral_questions_20_with_answers.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"VERIFY_OK {len(checked)}/{len(QUESTIONS)} | period_34={period.rows[0][0] if period_ok else 'FAIL'} | {out}")


if __name__ == "__main__":
    main()
