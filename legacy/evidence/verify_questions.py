#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""离线校验 data/eval/questions.json。

不调用大模型，只做三件事：
1. 结构校验：题号唯一、六维取值都在 dims_schema 允许范围内；
2. 金标准可执行：逐题在题集声明的库上执行，行数必须等于 expect_rows；
3. 表名解析：用 sqlglot 取金标准 SQL 引用的表，必须全部属于该库。

改过题集之后跑一次，能挡住"抄错 SQL / 行数对不上 / 表名拼错"。

用法::

    ./.venv/Scripts/python.exe scripts/verify_questions.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pymysql
import sqlglot
from sqlglot import exp

ROOT = Path(__file__).resolve().parents[1]
QUESTIONS = ROOT / "data" / "eval" / "questions.json"


def read_env() -> dict[str, str]:
    out: dict[str, str] = {}
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            out[key.strip()] = value.strip()
    return out


def main() -> int:
    payload = json.loads(QUESTIONS.read_text(encoding="utf-8"))
    questions = payload["questions"]
    schema = payload["dims_schema"]
    db = payload["db"]
    failures: list[str] = []

    ids = [q["id"] for q in questions]
    if len(ids) != len(set(ids)):
        failures.append(f"题号重复：{ids}")
    print(f"题目数：{len(questions)}（{ids[0]} … {ids[-1]}）")

    for q in questions:
        dims = q.get("dims", {})
        for key, allowed in schema.items():
            if key not in dims:
                failures.append(f"{q['id']} 缺维度 {key}")
            elif dims[key] not in allowed:
                failures.append(f"{q['id']} 维度 {key}={dims[key]} 不在 {allowed}")

    env = read_env()
    conn = pymysql.connect(
        host=env.get("MYSQL_HOST", "127.0.0.1"),
        port=int(env.get("MYSQL_PORT", "3306")),
        user=env.get("MYSQL_USER", "root"),
        password=env.get("MYSQL_PASSWORD", ""),
        database=db,
        charset="utf8mb4",
    )

    with conn.cursor() as cur:
        cur.execute("SHOW TABLES")
        db_tables = {row[0].lower() for row in cur.fetchall()}
        print(f"库 {db}：{len(db_tables)} 张表 -> {sorted(db_tables)}")

    all_tables: dict[str, set[str]] = {}
    for q in questions:
        try:
            tree = sqlglot.parse_one(q["sql"], read="mysql")
            tables = {t.name.lower() for t in tree.find_all(exp.Table) if t.name}
        except Exception as exc:  # noqa: BLE001 - 解析失败要显式报出来
            failures.append(f"{q['id']} SQL 解析失败：{type(exc).__name__}: {exc}")
            continue
        all_tables[q["id"]] = tables
        unknown = tables - db_tables
        if unknown:
            failures.append(f"{q['id']} 引用了不存在的表：{sorted(unknown)}")

        with conn.cursor() as cur:
            try:
                cur.execute(q["sql"])
                rows = cur.fetchall()
            except Exception as exc:  # noqa: BLE001
                failures.append(f"{q['id']} 执行失败：{type(exc).__name__}: {exc}")
                continue
        if len(rows) != q["expect_rows"]:
            failures.append(f"{q['id']} 行数不符：expect={q['expect_rows']} actual={len(rows)}")
        if not rows:
            failures.append(f"{q['id']} 结果为空")

    conn.close()

    print("\n每题引用的表：")
    for qid, tables in all_tables.items():
        print(f"  {qid}: {sorted(tables)}")

    if failures:
        print(f"\n校验失败 {len(failures)} 项：")
        for item in failures:
            print(f"  - {item}")
        return 1
    print("\n校验全部通过：结构、金标准执行、行数、表名解析")
    return 0


if __name__ == "__main__":
    sys.exit(main())
