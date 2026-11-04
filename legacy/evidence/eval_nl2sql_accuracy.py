#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""bi-nl2sql 准确性批量评测执行器。

对 ``data/eval/questions.json`` 中的 66 道多维度问题逐题调用模型的完整流水线
（召回 → SQL 生成 → 安全校验 → 只读执行），并与金标准 SQL 的结果集做等价判定。

## 评测口径

单题判定分五档（互斥且穷尽），保证"模型没生成 SQL"不会被误算成"结果不对"：

```
no_sql        模型未返回可用 SQL（调用失败 / 空响应）
invalid_sql   SQL 未通过安全校验（方言违规、写操作等）
exec_error    SQL 通过校验但在业务库执行失败（语法/字段错）
wrong_result  执行成功但结果集与金标准不等价
correct       结果集等价 —— 端到端准确
```

准确率有三个口径，报告里分开呈现，避免混淆：

* **SQL 产出率** = (total - no_sql - invalid_sql) / total —— 能不能写出可用 SQL
* **执行成功率** = (total - no_sql - invalid_sql - exec_error) / total —— SQL 能不能跑通
* **端到端准确率** = correct / total —— 结果对不对（本文件的主指标）

另有一个**归因指标**不参与判定：**表级召回**（金标准 SQL 需要的表里，
有多少张真的被注入了 Prompt）。它用来看"端到端掉分是召回层没给表，
还是生成/执行环节出错"，也单独统计"零命中→回退整库"的题数，
避免覆盖率满分掩盖"检索一条没命中"。

## 环境隔离（重要）

评测使用独立的业务库、知识库、向量库与 token 账本，**绝不污染既有资产**：

```
BUSINESS_DB_URI    → shop_db（评测业务库）
MYSQL_DATABASE     → shop_db（执行器连的库，必须与画像同库）
UKF_DB_PATH        → data/eval/ukf_shop.db
VECTOR_STORE_PATH  → data/eval/vector_store
TOKEN_USAGE_PATH   → data/eval/runs/<run>/token_usage.jsonl
```

用法::

    python scripts/eval_nl2sql_accuracy.py                    # 全量 66 题
    python scripts/eval_nl2sql_accuracy.py --limit 3          # 冒烟
    python scripts/eval_nl2sql_accuracy.py --ids Q01,Q46      # 指定题目
"""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import os
import re
import sys
import time
import traceback
from collections import defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

EVAL_DIR = ROOT / "data" / "eval"
EVAL_DB = "shop_db"          # 默认评测业务库；可用 --db 覆盖


def iso_paths(db: str) -> tuple[Path, Path]:
    """按业务库名派生知识库与向量库路径（**不带方言后缀**）。

    不同数据集的词典/向量**必须物理隔离**：Chroma 按 id 覆盖，
    两库同名字段（``column:orders.total_amount``）会互相顶掉。

    ⚠️ 这里只给"数据集标签"，**不要自己加 ``__mysql``** ——
    系统会按方言自动追加（``ukf_shop.db`` → 实际写 ``ukf_shop__mysql.db``）。
    自己再加一次会得到 ``ukf_business_v2__mysql__mysql.db``，路径与预期不符。
    """
    if db == "shop_db":
        return EVAL_DIR / "ukf_shop.db", EVAL_DIR / "vector_store"
    safe = "".join(ch if (ch.isalnum() or ch in "-_") else "_" for ch in db)
    return EVAL_DIR / f"ukf_{safe}.db", EVAL_DIR / f"vector_store_{safe}"


# --------------------------------------------------------------------------- #
# 0. 环境隔离：必须在导入 src.* 之前完成（settings 在导入时即求值）
# --------------------------------------------------------------------------- #
def _read_dotenv(path: Path) -> dict[str, str]:
    """极简 .env 读取（不依赖 python-dotenv，避免导入顺序问题）。"""
    result: dict[str, str] = {}
    if not path.exists():
        return result
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        result[key.strip()] = value.strip()
    return result


def setup_env(run_dir: Path, db: str = EVAL_DB) -> dict[str, str]:
    """把评测环境变量写入 os.environ，返回生效的配置摘要。

    ``load_dotenv(override=False)`` 决定了真实环境变量优先于 .env，
    因此这里设置的值一定会生效。
    """
    global EVAL_DB
    EVAL_DB = db
    env = _read_dotenv(ROOT / ".env")
    host = env.get("MYSQL_HOST", "127.0.0.1")
    port = env.get("MYSQL_PORT", "3306")
    user = env.get("MYSQL_USER", "root")
    password = env.get("MYSQL_PASSWORD", "")

    credential = quote(user, safe="")
    if password:
        credential = f"{credential}:{quote(password, safe='')}"
    uri = f"mysql://{credential}@{host}:{port}/{db}"

    ukf_path, vector_path = iso_paths(db)
    os.environ["MYSQL_DATABASE"] = db                 # 执行器连的库
    os.environ["BUSINESS_DB_URI"] = uri               # 方言/画像/知识库路径的单一真源
    os.environ["UKF_DB_PATH"] = str(ukf_path)
    os.environ["VECTOR_STORE_PATH"] = str(vector_path)
    os.environ["TOKEN_USAGE_PATH"] = str(run_dir / "token_usage.jsonl")
    return {
        "business_db_uri": f"mysql://{user}:***@{host}:{port}/{db}",
        "ukf_db_path": os.environ["UKF_DB_PATH"],
        "vector_store_path": os.environ["VECTOR_STORE_PATH"],
        "token_usage_path": os.environ["TOKEN_USAGE_PATH"],
        "db_note": f"{db}（MySQL）",
        "db": db,
    }


# --------------------------------------------------------------------------- #
# 1. 结果集比较
# --------------------------------------------------------------------------- #
def norm_value(value) -> object:
    """把单元格值归一化到可比较形式。

    - ``Decimal`` / 数值 → round 2 位（吸收"模型 ROUND 了而金标准没 ROUND"的差异）
    - 日期时间 → ISO 字符串
    - ``None`` → None；其余 → strip 后的字符串
    """
    if value is None:
        return None
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, Decimal):
        return round(float(value), 2)
    if isinstance(value, (int, float)):
        return round(float(value), 2)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, bytes):
        try:
            return value.decode("utf-8").strip()
        except UnicodeDecodeError:
            return value.hex()
    text = value.strip() if isinstance(value, str) else str(value).strip()
    # 百分号格式与裸数值等价：题面要求"用百分数表示"时，'44.03%' 与 44.03 语义相同
    # （模型加 % 符合题面，金标准不加也不影响数值本身；真正的错误是精度丢失，如 44.00% vs 44.03）
    if text.endswith("%"):
        text = text[:-1].strip()
    # 纯数字字符串与数值等价：模型用 YEAR() 返回 2024、用 DATE_FORMAT 返回 '2024'，
    # 二者语义相同，不应因此判错。
    try:
        return round(float(text), 2)
    except ValueError:
        return text


def canon_rows(rows, columns: list[int] | None = None) -> list[tuple]:
    """把结果集规范化为"行元组的列表"。

    :param rows: 原始结果行。
    :param columns: 只保留这些列（1-based）；``None`` 表示保留全部列。
        用于"榜首大量并列"的题目 —— 此时行内容里的名称列不构成判定依据。
    """
    out: list[tuple] = []
    for row in rows or []:
        values = [norm_value(v) for v in row]
        if columns:
            values = [values[i - 1] for i in columns if 0 < i <= len(values)]
        out.append(tuple(values))
    return out


#: 数值比较容差。金标准用 MySQL ``ROUND``（四舍五入），模型常直接返回全精度值，
#: 二者在"半分位"处会差 1 个末位（如 7842.735 → MySQL 7842.74、Python round 7842.73）。
#: 0.011 足以吸收这类舍入约定差异，又远小于真实精度错误（如 44.00% vs 44.03%）。
NUM_TOL: float = 0.011


def _sort_key(row: tuple) -> tuple:
    return tuple(str(v) for v in row)


def _values_equal(a, b, tol: float = NUM_TOL) -> bool:
    """单格比较：两边都是数值时允许 ``tol`` 的末位差。"""
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(float(a) - float(b)) <= tol
    return a == b


def _row_equal(a: tuple, b: tuple, tol: float = NUM_TOL) -> bool:
    return len(a) == len(b) and all(_values_equal(x, y, tol) for x, y in zip(a, b))


def _rows_equal(gold: list[tuple], pred: list[tuple], tol: float = NUM_TOL) -> bool:
    """忽略行序判断两组行是否一一对应。

    用贪心配对而不是"排序后逐行比"：数值容差下字符串排序可能把
    7842.73 / 7842.74 这类行排到不同位置，造成假不等价。
    """
    if len(gold) != len(pred):
        return False
    remaining = list(pred)
    for g_row in gold:
        for idx, p_row in enumerate(remaining):
            if _row_equal(g_row, p_row, tol):
                remaining.pop(idx)
                break
        else:
            return False
    return True


def _project(rows: list[tuple], cols: tuple[int, ...]) -> list[tuple]:
    return [tuple(r[i] for i in cols) for r in rows]


# --------------------------------------------------------------------------- #
# 1b. 表级召回
# --------------------------------------------------------------------------- #
_TABLE_REF = re.compile(r"\b(?:FROM|JOIN)\s+`?([A-Za-z_][\w]*)`?", re.IGNORECASE)


def parse_tables(sql: str | None) -> list[str]:
    """解析 SQL 引用的表名（小写、去重、排序）。

    优先用 sqlglot；未安装或写法超出解析器能力时退回正则兜底。
    评测必须能降级跑完 —— ``sqlglot`` 属于 extra，缺失是降级而非崩溃。
    """
    if not sql:
        return []
    try:
        import sqlglot
        from sqlglot import exp

        tree = sqlglot.parse_one(sql, read="mysql")
        names = {t.name.lower() for t in tree.find_all(exp.Table) if t.name}
        if names:
            return sorted(names)
    except Exception:  # noqa: BLE001 - 解析失败交给正则
        pass
    return sorted({match.group(1).lower() for match in _TABLE_REF.finditer(sql)})


def hit_tables_from_entity_ids(entity_ids: list[str]) -> list[str]:
    """从 ``column:orders.total_amount`` 形态的实体 ID 里取出命中表。

    只有 ``column`` 类实体会带表名（见 ``build_entity_id``）；指标/术语类
    没有归属表，因此不能用来判断"有没有命中表"以外的任何事。
    """
    hit: set[str] = set()
    for entity_id in entity_ids or []:
        head, _, tail = str(entity_id).partition(":")
        if head == "column" and "." in tail:
            hit.add(tail.split(".", 1)[0].lower())
    return sorted(hit)


def compare_result(gold_rows, pred_rows, compare_columns: list[int] | None = None,
                   allow_superset: bool = False) -> tuple[bool, str]:
    """比较两个结果集是否等价（忽略行序与列名）。

    :param compare_columns: 只比较这些列（1-based）。
    :param allow_superset: 允许**模型多返回若干列**——此时只要金标准的列
        能从模型结果里"投影"出来（行数一致、逐行数值等价），就判为正确。
        用途：``SELECT 渠道, 金额, 占比`` 与 ``SELECT 渠道, 占比`` 都能回答
        "各渠道占比是多少"，多带一列基准金额是冗余而非错误。
        默认关闭，以便与严格口径区分开（报告里两个口径分开呈现）。

    :returns: ``(是否等价, 说明)``。
    """
    gold = canon_rows(gold_rows, compare_columns)
    pred = canon_rows(pred_rows, compare_columns)
    if len(gold) != len(pred):
        return False, f"行数不同：预期 {len(gold)} 行，实际 {len(pred)} 行"
    if not gold:
        # 空集与空集等价（本题集已排除空结果，保留以防御）
        return True, "均为空结果"
    if _rows_equal(gold, pred):
        columns_note = f"（仅比较第 {compare_columns} 列）" if compare_columns else ""
        return True, f"结果集一致（{len(gold)} 行）{columns_note}"

    if allow_superset and not compare_columns:
        gold_w = len(gold[0])
        pred_w = len(pred[0]) if pred else 0
        if gold_w < pred_w <= 8:
            for cols in itertools.combinations(range(pred_w), gold_w):
                if _rows_equal(gold, _project(pred, cols)):
                    return True, (f"结果集一致（模型多返回 {pred_w - gold_w} 列；"
                                  f"第 {[c + 1 for c in cols]} 列为答案列）")

    # 给出第一处差异，便于人工复核
    g_set, p_set = sorted(gold, key=_sort_key), sorted(pred, key=_sort_key)
    for g_row, p_row in zip(g_set, p_set):
        if not _row_equal(g_row, p_row):
            return False, f"行内容不同：预期 {g_row}，实际 {p_row}"
    return False, "结果集不一致"


# --------------------------------------------------------------------------- #
# 2. 金标准结果集
# --------------------------------------------------------------------------- #
def load_golden(questions: list[dict], env: dict[str, str]) -> dict[str, dict]:
    """在评测业务库上执行全部金标准 SQL，得到预期结果集。"""
    import pymysql

    envfile = _read_dotenv(ROOT / ".env")
    conn = pymysql.connect(
        host=envfile.get("MYSQL_HOST", "127.0.0.1"),
        port=int(envfile.get("MYSQL_PORT", "3306")),
        user=envfile.get("MYSQL_USER", "root"),
        password=envfile.get("MYSQL_PASSWORD", ""),
        database=EVAL_DB,
        charset="utf8mb4",
    )
    golden: dict[str, dict] = {}
    try:
        for item in questions:
            with conn.cursor() as cur:
                cur.execute(item["sql"])
                rows = [list(r) for r in cur.fetchall()]
            golden[item["id"]] = {
                "row_count": len(rows),
                "rows": rows,
                "error": None,
            }
    finally:
        conn.close()
    return golden


# --------------------------------------------------------------------------- #
# 3. 单题执行
# --------------------------------------------------------------------------- #
def run_one(pipeline, item: dict, golden: dict, seq: int, batch: int) -> dict:
    """跑一题并返回完整日志记录。"""
    question = item["question"]
    started = datetime.now(timezone.utc)
    started_perf = time.perf_counter()

    record: dict = {
        "id": item["id"],
        "seq": seq,
        "batch": batch,
        "question": question,
        "dims": item.get("dims", {}),
        "golden_sql": item["sql"],
        "golden_row_count": golden.get("row_count"),
        "golden_rows": golden.get("rows"),
        "started_at": started.isoformat(timespec="seconds"),
        # 下面由执行结果填充
        "generated_sql": None,
        "is_valid": False,
        "validation_errors": [],
        "validation_warnings": [],
        "exec_ok": False,
        "exec_error": None,
        "pred_rows": None,
        "pred_row_count": None,
        "recalled_count": 0,
        "recalled_terms": [],
        "matched_entity_ids": [],
        # 表级召回：golden 是"该看到的表"，injected 是"实际给模型看的表"。
        "golden_tables": [],
        "injected_tables": [],
        "hit_tables": [],
        "pred_tables": [],
        "missing_tables": [],
        "table_recall": None,
        "recall_fallback": False,
        "pipeline_error": None,
        "timing": {},
        "elapsed_seconds": 0.0,
        "usage": {},
        "verdict": "no_sql",
        "verdict_reason": "",
    }

    record["golden_tables"] = parse_tables(item.get("sql"))

    try:
        result = pipeline.query_detailed(question, execute=True, source="eval")
        record["generated_sql"] = result.sql
        record["pred_tables"] = parse_tables(result.sql)
        record["is_valid"] = bool(result.is_valid)
        record["validation_errors"] = list(result.validation_errors)
        record["validation_warnings"] = list(result.validation_warnings)
        record["recalled_count"] = len(result.recalled)
        record["recalled_terms"] = [item_.title for item_ in result.recalled][:8]
        # 不做截断：表召回要靠它反推命中表，截断会低估召回
        record["matched_entity_ids"] = list(result.matched_entity_ids)
        injected = {name.lower() for name in (result.injected_tables or [])}
        record["injected_tables"] = sorted(injected)
        record["hit_tables"] = hit_tables_from_entity_ids(result.matched_entity_ids)
        missing = [name for name in record["golden_tables"] if name not in injected]
        record["missing_tables"] = missing
        record["table_recall"] = (
            round((len(record["golden_tables"]) - len(missing)) / len(record["golden_tables"]), 4)
            if record["golden_tables"] else None
        )
        # 零命中 → Schema 回退整库。此时覆盖率必然 100%，那不代表检索有效，
        # 必须单独计数，否则"检索完全没命中"会被覆盖率的满分掩盖。
        record["recall_fallback"] = bool(record["golden_tables"]) and not record["hit_tables"]
        record["timing"] = dict(result.timing)
        record["elapsed_seconds"] = round(result.elapsed_seconds, 3)
        record["usage"] = result.usage.model_dump()
        record["pipeline_error"] = result.error

        if result.execution is not None:
            record["exec_ok"] = bool(result.execution.is_ok)
            record["exec_error"] = result.execution.error
            record["pred_rows"] = [list(r) for r in result.execution.rows]
            record["pred_row_count"] = result.execution.row_count
            record["exec_elapsed_ms"] = result.execution.elapsed_ms

        # ---- 五档判定 ---- #
        if not result.sql:
            record["verdict"] = "no_sql"
            record["verdict_reason"] = result.error or "模型未返回 SQL"
        elif not result.is_valid:
            record["verdict"] = "invalid_sql"
            record["verdict_reason"] = "；".join(result.validation_errors)[:300] or "未通过安全校验"
        elif result.execution is None or not result.execution.is_ok:
            record["verdict"] = "exec_error"
            record["verdict_reason"] = (result.execution.error if result.execution else "未执行")[:300]
        else:
            matched, why = compare_result(
                golden.get("rows") or [],
                result.execution.rows,
                compare_columns=item.get("compare_columns"),
            )
            record["verdict"] = "correct" if matched else "wrong_result"
            record["verdict_reason"] = why
    except Exception as exc:  # noqa: BLE001 - 单题异常不能中断整轮评测
        record["verdict"] = "no_sql"
        record["pipeline_error"] = f"{type(exc).__name__}: {exc}"
        record["verdict_reason"] = record["pipeline_error"][:300]
        record["traceback"] = traceback.format_exc()[-1500:]

    record["finished_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    record["wall_seconds"] = round(time.perf_counter() - started_perf, 3)
    return record


# --------------------------------------------------------------------------- #
# 4. 汇总
# --------------------------------------------------------------------------- #
DIMENSIONS = ["query_type", "aggregation", "join", "filter", "time", "group_order"]

VERDICT_LABEL = {
    "correct": "结果正确",
    "wrong_result": "结果不符",
    "exec_error": "执行失败",
    "invalid_sql": "校验拦截",
    "no_sql": "未生成 SQL",
}


def summarize(records: list[dict]) -> dict:
    """按总体 + 六个维度汇总准确率。"""

    def block(items: list[dict]) -> dict:
        total = len(items)
        counts = defaultdict(int)
        for r in items:
            counts[r["verdict"]] += 1
        correct = counts["correct"]
        usable = total - counts["no_sql"] - counts["invalid_sql"]
        return {
            "total": total,
            "correct": correct,
            "accuracy": round(correct / total * 100, 2) if total else 0.0,
            "sql_usable_rate": round(usable / total * 100, 2) if total else 0.0,
            "exec_success_rate": round(
                (total - counts["no_sql"] - counts["invalid_sql"] - counts["exec_error"]) / total * 100, 2
            ) if total else 0.0,
            "verdicts": {VERDICT_LABEL[k]: counts[k] for k in VERDICT_LABEL if counts[k]},
            "raw_verdicts": dict(counts),
        }

    overall = block(records)
    by_dim: dict[str, dict[str, dict]] = {}
    for dim in DIMENSIONS:
        buckets: dict[str, list[dict]] = defaultdict(list)
        for r in records:
            buckets[r["dims"].get(dim, "未标注")].append(r)
        by_dim[dim] = {
            key: block(items)
            for key, items in sorted(buckets.items(), key=lambda kv: -len(kv[1]))
        }

    # token / 耗时
    total_tokens = sum(r["usage"].get("total_tokens", 0) for r in records)
    total_calls = sum(r["usage"].get("calls", 0) for r in records)
    total_wall = round(sum(r["wall_seconds"] for r in records), 2)
    stage = defaultdict(float)
    for r in records:
        for key, value in (r.get("timing") or {}).items():
            stage[key] += float(value)

    # 按批次（时间段）汇总 token 消耗
    by_batch: dict[str, dict] = {}
    for r in records:
        key = str(r["batch"])
        b = by_batch.setdefault(key, {
            "batch": r["batch"], "questions": 0, "total_tokens": 0,
            "prompt_tokens": 0, "completion_tokens": 0, "calls": 0,
            "wall_seconds": 0.0, "correct": 0,
            "first_started_at": r["started_at"], "last_finished_at": r["finished_at"],
        })
        b["questions"] += 1
        b["total_tokens"] += r["usage"].get("total_tokens", 0)
        b["prompt_tokens"] += r["usage"].get("prompt_tokens", 0)
        b["completion_tokens"] += r["usage"].get("completion_tokens", 0)
        b["calls"] += r["usage"].get("calls", 0)
        b["wall_seconds"] = round(b["wall_seconds"] + r["wall_seconds"], 2)
        b["correct"] += 1 if r["verdict"] == "correct" else 0
        b["last_finished_at"] = r["finished_at"]
    batch_list = [by_batch[k] for k in sorted(by_batch, key=lambda x: int(x))]

    # 表级召回：回答"模型有没有看到该看的表"。它与端到端准确率互补 ——
    # 端到端掉分时，这个指标能区分是召回层没给表，还是生成/执行环节出错。
    # 老 records.jsonl 没有这些字段，一律按"未记录"跳过（summarize 也可重跑旧目录）。
    scored = [r for r in records if r.get("golden_tables")]
    missing_counter: dict[str, int] = defaultdict(int)
    for r in scored:
        for name in r.get("missing_tables") or []:
            missing_counter[name] += 1
    full_recall = sum(1 for r in scored if not (r.get("missing_tables") or []))
    fallback_total = sum(1 for r in scored if r.get("recall_fallback"))
    recall_block = {
        "scored": len(scored),
        "avg_table_recall": (
            round(sum(r.get("table_recall") or 0.0 for r in scored) / len(scored) * 100, 2)
            if scored else 0.0
        ),
        "full_recall": full_recall,
        "full_recall_rate": round(full_recall / len(scored) * 100, 2) if scored else 0.0,
        "fallback": fallback_total,
        "fallback_rate": round(fallback_total / len(scored) * 100, 2) if scored else 0.0,
        "missing_top": [
            {"table": name, "count": count}
            for name, count in sorted(missing_counter.items(), key=lambda kv: (-kv[1], kv[0]))[:6]
        ],
    }

    return {
        "overall": overall,
        "by_dimension": by_dim,
        "recall": recall_block,
        "cost": {
            "total_tokens": total_tokens,
            "prompt_tokens": sum(r["usage"].get("prompt_tokens", 0) for r in records),
            "completion_tokens": sum(r["usage"].get("completion_tokens", 0) for r in records),
            "llm_calls": total_calls,
            "avg_tokens_per_question": round(total_tokens / len(records), 1) if records else 0.0,
            "usage_missing_calls": sum(r["usage"].get("usage_missing_calls", 0) for r in records),
            "total_wall_seconds": total_wall,
            "avg_wall_seconds": round(total_wall / len(records), 2) if records else 0.0,
            "stage_seconds": {k: round(v, 2) for k, v in sorted(stage.items(), key=lambda kv: -kv[1])},
        },
        "by_batch": batch_list,
    }


# --------------------------------------------------------------------------- #
# 5. 报告
# --------------------------------------------------------------------------- #
def write_run_log(records: list[dict], path: Path, summary: dict) -> None:
    """写人类可读的逐题运行日志（Markdown）。"""
    lines: list[str] = ["# bi-nl2sql 准确性评测 · 逐题运行日志", ""]
    lines.append(f"- 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append(f"- 题目总数：{len(records)}")
    lines.append(f"- 整体准确率：**{summary['overall']['accuracy']}%**")
    lines.append("")
    for r in records:
        mark = {"correct": "✅", "wrong_result": "❌", "exec_error": "💥",
                "invalid_sql": "⛔", "no_sql": "🚫"}.get(r["verdict"], "?")
        lines.append(f"## {mark} {r['id']} · {r['question']}")
        lines.append("")
        dims = r["dims"]
        lines.append(f"- **维度**：{' / '.join(f'{k}={v}' for k, v in dims.items())}")
        lines.append(f"- **判定**：{VERDICT_LABEL.get(r['verdict'], r['verdict'])} —— {r['verdict_reason']}")
        usage = r["usage"]
        lines.append(
            f"- **耗时**：{r['elapsed_seconds']}s（召回 {r['timing'].get('recall', '-')}s / "
            f"生成 {r['timing'].get('generate', '-')}s / 执行 {r['timing'].get('execute', '-')}s）"
            f"｜**token**：输入 {usage.get('prompt_tokens', 0)} + 输出 {usage.get('completion_tokens', 0)} "
            f"= {usage.get('total_tokens', 0)}（{usage.get('calls', 0)} 次调用）"
        )
        lines.append(f"- **召回**：{r['recalled_count']} 条知识")
        if r.get("golden_tables"):
            miss = r.get("missing_tables") or []
            need = len(r["golden_tables"])
            miss_note = f"，缺 {'、'.join(miss)}" if miss else ""
            fallback_note = "（零命中，回退整库）" if r.get("recall_fallback") else ""
            recall_pct = round((r.get("table_recall") or 0.0) * 100)
            lines.append(
                f"- **表召回**：需 {need} 张、覆盖 {need - len(miss)} 张（{recall_pct}%）"
                f"，共注入 {len(r.get('injected_tables') or [])} 张{miss_note}{fallback_note}"
            )
        lines.append("")
        lines.append("**金标准 SQL**")
        lines.append("```sql")
        lines.append(r["golden_sql"])
        lines.append("```")
        lines.append(f"预期结果（{r['golden_row_count']} 行）：`{json.dumps(r['golden_rows'], ensure_ascii=False, default=str)[:400]}`")
        lines.append("")
        lines.append("**模型生成 SQL**")
        lines.append("```sql")
        lines.append(r["generated_sql"] or "-- 未生成")
        lines.append("```")
        pred_desc = "未执行" if r["pred_rows"] is None else f"{r['pred_row_count']} 行：`{json.dumps(r['pred_rows'], ensure_ascii=False, default=str)[:400]}`"
        lines.append(f"实际结果：{pred_desc}")
        if r["exec_error"]:
            lines.append(f"执行错误：`{r['exec_error'][:300]}`")
        if r["validation_errors"]:
            lines.append(f"校验错误：`{'; '.join(r['validation_errors'])[:300]}`")
        lines.append("")
        lines.append("---")
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def write_report(summary: dict, records: list[dict], path: Path, env_info: dict,
                 model_name: str = "", attribution: dict | None = None) -> None:
    """写 HTML 汇总报告。"""
    ov = summary["overall"]
    cost = summary["cost"]
    attribution = attribution or {}

    def bar(pct: float, color: str) -> str:
        width = max(2.0, min(100.0, pct))
        return (f'<div style="background:#eef1f5;border-radius:4px;height:10px;width:130px;'
                f'display:inline-block;vertical-align:middle;overflow:hidden">'
                f'<div style="background:{color};height:10px;width:{width}%"></div></div>')

    def color_of(pct: float) -> str:
        if pct >= 85:
            return "#2f9e44"
        if pct >= 70:
            return "#f59f00"
        return "#e03131"

    # ---- 维度表 ----
    dim_rows: list[str] = []
    for dim, buckets in summary["by_dimension"].items():
        dim_label = {
            "query_type": "查询类型", "aggregation": "聚合方式", "join": "多表关联",
            "filter": "过滤条件", "time": "时间范围", "group_order": "排序与分组",
        }[dim]
        dim_rows.append(
            f'<tr class="dimhead"><td colspan="4">{dim_label}</td></tr>'
        )
        for key, stat in buckets.items():
            acc = stat["accuracy"]
            dim_rows.append(
                f"<tr><td class='k'>{key}</td><td class='n'>{stat['total']}</td>"
                f"<td class='n'>{stat['correct']}</td>"
                f"<td>{bar(acc, color_of(acc))} <b style='color:{color_of(acc)}'>{acc}%</b></td></tr>"
            )

    # ---- 维度对比（跨维度对比分析）----
    compare_rows: list[str] = []
    for dim, buckets in summary["by_dimension"].items():
        total = sum(s["total"] for s in buckets.values())
        correct = sum(s["correct"] for s in buckets.values())
        acc = round(correct / total * 100, 2) if total else 0.0
        worst = min(buckets.items(), key=lambda kv: (kv[1]["accuracy"], -kv[1]["total"]))
        best = max(buckets.items(), key=lambda kv: (kv[1]["accuracy"], kv[1]["total"]))
        compare_rows.append(
            f"<tr><td>{dim}</td><td class='n'>{total}</td>"
            f"<td>{bar(acc, color_of(acc))} <b>{acc}%</b></td>"
            f"<td>{best[0]}（{best[1]['accuracy']}%）</td>"
            f"<td>{worst[0]}（{worst[1]['accuracy']}%）</td></tr>"
        )

    # ---- 失败归因（人工分析结论，来自 data/eval/attribution.json）---- #
    failures_meta = attribution.get("failures", {})
    attr_rows: list[str] = []
    for r in records:
        if r["verdict"] == "correct":
            continue
        meta = failures_meta.get(r["id"], {})
        attr_rows.append(
            f"<tr><td>{r['id']}</td>"
            f"<td><b>{meta.get('category', '待分析')}</b>"
            f"<div class='reason'>{meta.get('severity', '')}</div></td>"
            f"<td class='reason'>{meta.get('root_cause') or r['verdict_reason'][:200]}</td>"
            f"<td class='reason'>{meta.get('evidence', '')}</td></tr>"
        )
    if not attr_rows:
        attr_rows.append("<tr><td colspan='4'>无需归因，全部通过</td></tr>")

    notes_html = "".join(
        f"<li><b>{n.get('title', '')}</b><br><span class='reason'>{n.get('detail', '')}</span></li>"
        for n in attribution.get("notes", [])
    ) or "<li>无</li>"
    concl_html = "".join(
        f"<li>{c}</li>" for c in attribution.get("conclusions", [])
    ) or "<li>无</li>"

    # ---- 失败清单 ----
    fail_rows: list[str] = []
    for r in records:
        if r["verdict"] == "correct":
            continue
        badge = {"wrong_result": "结果不符", "exec_error": "执行失败",
                 "invalid_sql": "校验拦截", "no_sql": "未生成"}.get(r["verdict"], r["verdict"])
        fail_rows.append(
            f"<tr><td>{r['id']}</td><td class='q'>{r['question']}</td>"
            f"<td><span class='badge b-{r['verdict']}'>{badge}</span></td>"
            f"<td class='reason'>{r['verdict_reason'][:160]}</td></tr>"
        )
    if not fail_rows:
        fail_rows.append("<tr><td colspan='4'>全部通过 🎉</td></tr>")

    # ---- 批次 token ----
    batch_rows = "".join(
        f"<tr><td>第 {b['batch']} 批</td><td class='n'>{b['questions']}</td>"
        f"<td class='n'>{b['total_tokens']:,}</td><td class='n'>{b['prompt_tokens']:,}</td>"
        f"<td class='n'>{b['completion_tokens']:,}</td><td class='n'>{b['calls']}</td>"
        f"<td class='n'>{b['wall_seconds']}s</td>"
        f"<td class='n'>{round(b['correct'] / b['questions'] * 100, 1) if b['questions'] else 0}%</td>"
        f"<td class='ts'>{b['first_started_at'][11:19]} → {b['last_finished_at'][11:19]} UTC</td></tr>"
        for b in summary["by_batch"]
    )

    verdict_cards = "".join(
        f"<div class='vcard'><div class='vnum'>{v}</div><div class='vlabel'>{k}</div></div>"
        for k, v in ov["verdicts"].items()
    )

    # ---- 表级召回卡片（老 run 目录没有该字段时整块跳过）---- #
    rc = summary.get("recall") or {}
    recall_card = ""
    if rc.get("scored"):
        missing_desc = "、".join(
            f"{m['table']}×{m['count']}" for m in rc.get("missing_top") or []
        ) or "无"
        recall_card = (
            f'<div class="card"><div class="label">表级召回（覆盖率）</div>'
            f'<div class="value" style="color:{color_of(rc["avg_table_recall"])}">'
            f'{rc["avg_table_recall"]}%</div>'
            f'<div class="hint">{rc["full_recall"]}/{rc["scored"]} 题表集全覆盖 · '
            f'零命中兜底 {rc["fallback"]} 题 · 最常缺 {missing_desc}</div></div>'
        )

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>bi-nl2sql 准确性评测报告</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{ font-family: -apple-system, "Segoe UI", "Microsoft YaHei", sans-serif;
         background:#f6f8fa; color:#1f2328; margin:0; padding:32px 20px; line-height:1.6; }}
  .wrap {{ max-width:1180px; margin:0 auto; }}
  h1 {{ font-size:24px; margin:0 0 6px; }}
  h2 {{ font-size:17px; margin:34px 0 12px; padding-left:10px; border-left:4px solid #4c6ef5; }}
  .sub {{ color:#6b7280; font-size:13px; margin-bottom:22px; }}
  .cards {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(170px,1fr)); gap:14px; }}
  .card {{ background:#fff; border:1px solid #e5e7eb; border-radius:10px; padding:16px 18px; }}
  .card .label {{ font-size:12px; color:#6b7280; letter-spacing:.4px; }}
  .card .value {{ font-size:26px; font-weight:650; margin-top:6px; }}
  .card .hint {{ font-size:12px; color:#9ca3af; margin-top:2px; }}
  .vstats {{ display:flex; gap:10px; flex-wrap:wrap; margin-top:14px; }}
  .vcard {{ background:#fff; border:1px solid #e5e7eb; border-radius:8px; padding:10px 16px; text-align:center; min-width:96px; }}
  .vnum {{ font-size:20px; font-weight:600; }}
  .vlabel {{ font-size:12px; color:#6b7280; }}
  table {{ width:100%; border-collapse:collapse; background:#fff; border:1px solid #e5e7eb;
           border-radius:10px; overflow:hidden; font-size:13.5px; }}
  th, td {{ padding:9px 12px; text-align:left; border-bottom:1px solid #f0f1f3; }}
  th {{ background:#fafbfc; font-weight:600; color:#374151; font-size:12.5px; }}
  tr:last-child td {{ border-bottom:none; }}
  td.n, th.n {{ text-align:right; font-variant-numeric:tabular-nums; }}
  td.k {{ font-weight:600; }}
  tr.dimhead td {{ background:#f3f5f9; font-weight:650; color:#374151; }}
  .q {{ max-width:420px; }}
  .reason {{ color:#6b7280; font-size:12.5px; max-width:420px; }}
  .ts {{ color:#9ca3af; font-size:12px; }}
  .badge {{ padding:2px 9px; border-radius:20px; font-size:12px; white-space:nowrap; }}
  .b-wrong_result {{ background:#fff5f5; color:#c92a2a; border:1px solid #ffc9c9; }}
  .b-exec_error {{ background:#fff4e6; color:#d9480f; border:1px solid #ffd8a8; }}
  .b-invalid_sql {{ background:#f3f0ff; color:#6741d9; border:1px solid #d0bfff; }}
  .b-no_sql {{ background:#f1f3f5; color:#495057; border:1px solid #dee2e6; }}
  pre {{ background:#f8f9fb; border:1px solid #eceef1; border-radius:8px; padding:12px;
         overflow:auto; font-size:12.5px; line-height:1.5; }}
  .note {{ background:#fff; border:1px solid #e5e7eb; border-left:4px solid #4c6ef5;
           border-radius:8px; padding:14px 18px; font-size:13.5px; }}
  .note ul {{ margin:8px 0 0; padding-left:20px; }}
  code {{ background:#f1f3f5; padding:1px 5px; border-radius:4px; font-size:12.5px; }}
  .kv {{ font-size:13px; color:#4b5563; }}
</style>
</head>
<body>
<div class="wrap">
  <h1>bi-nl2sql 准确性评测报告</h1>
  <div class="sub">
    业务库 <code>{env_info.get('db_note', EVAL_DB)}</code>&nbsp;·&nbsp;
    题目 {ov['total']} 道，覆盖 6 个维度&nbsp;·&nbsp;
    模型 <code>{model_name}</code>&nbsp;·&nbsp;
    生成时间 {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
  </div>

  <div class="cards">
    <div class="card"><div class="label">端到端准确率</div>
      <div class="value" style="color:{color_of(ov['accuracy'])}">{ov['accuracy']}%</div>
      <div class="hint">{ov['correct']} / {ov['total']} 题结果完全正确</div></div>
    <div class="card"><div class="label">SQL 产出率</div>
      <div class="value">{ov['sql_usable_rate']}%</div>
      <div class="hint">通过安全校验的比例</div></div>
    <div class="card"><div class="label">执行成功率</div>
      <div class="value">{ov['exec_success_rate']}%</div>
      <div class="hint">SQL 能在业务库跑通</div></div>
    <div class="card"><div class="label">token 总消耗</div>
      <div class="value">{cost['total_tokens']:,}</div>
      <div class="hint">平均 {cost['avg_tokens_per_question']:,.0f} / 题</div></div>
    <div class="card"><div class="label">总耗时</div>
      <div class="value">{cost['total_wall_seconds']:.0f}s</div>
      <div class="hint">平均 {cost['avg_wall_seconds']}s / 题</div></div>
    {recall_card}
  </div>

  <div class="vstats">{verdict_cards}</div>

  <h2>一、按维度汇总准确率</h2>
  <table>
    <thead><tr><th>维度取值</th><th class="n">题量</th><th class="n">正确</th><th>准确率</th></tr></thead>
    <tbody>{''.join(dim_rows)}</tbody>
  </table>

  <h2>二、维度间对比分析</h2>
  <table>
    <thead><tr><th>维度</th><th class="n">题量</th><th>整体准确率</th><th>表现最好</th><th>表现最弱</th></tr></thead>
    <tbody>{''.join(compare_rows)}</tbody>
  </table>

  <h2>三、失败归因分析</h2>
  <table>
    <thead><tr><th style="width:60px">题号</th><th style="width:190px">错误类型</th>
      <th>根因</th><th style="width:250px">数据证据</th></tr></thead>
    <tbody>{''.join(attr_rows)}</tbody>
  </table>
  <div class="note" style="margin-top:14px">
    <b>其它发现</b>
    <ul>{notes_html}</ul>
  </div>

  <h2>四、token 消耗与时间段分布</h2>
  <table>
    <thead><tr><th>批次</th><th class="n">题量</th><th class="n">总 token</th><th class="n">输入</th>
      <th class="n">输出</th><th class="n">调用次数</th><th class="n">耗时</th><th class="n">准确率</th><th>时间段（UTC）</th></tr></thead>
    <tbody>{batch_rows}</tbody>
  </table>
  <div class="note" style="margin-top:14px">
    <b>token 去向</b>：输入 {cost['prompt_tokens']:,} / 输出 {cost['completion_tokens']:,}，
    共 {cost['llm_calls']} 次大模型调用。
    各阶段累计耗时：{('；'.join(f'{k} {v}s' for k, v in cost['stage_seconds'].items())) or '无'}。
  </div>

  <h2>五、未通过题目清单</h2>
  <table>
    <thead><tr><th>题号</th><th>问题</th><th>判定</th><th>原因</th></tr></thead>
    <tbody>{''.join(fail_rows)}</tbody>
  </table>

  <h2>六、结论与建议</h2>
  <div class="note">
    <ul>{concl_html}</ul>
  </div>

  <h2>七、评测环境与口径</h2>
  <div class="note">
    <ul>
      <li>业务库：<code>{env_info['business_db_uri']}</code>（评测专用库，与生产库物理隔离）</li>
      <li>知识库：<code>{env_info['ukf_db_path']}</code>；向量库：<code>{env_info['vector_store_path']}</code></li>
      <li>判定口径：结果集等价（忽略行序与列名），数值统一 2 位小数；<b>SQL 写法不同但结果一致判为正确</b></li>
      <li>五档判定互斥：结果正确 / 结果不符 / 执行失败 / 校验拦截 / 未生成 SQL</li>
    </ul>
  </div>
</div>
</body>
</html>
"""
    path.write_text(html, encoding="utf-8")


# --------------------------------------------------------------------------- #
# 主流程
# --------------------------------------------------------------------------- #
def load_attribution(run_dir: Path | None = None) -> dict:
    """读取人工失败归因。

    查找顺序：先看 ``<run_dir>/attribution.json``（该轮专门写的归因），
    再回退到 ``data/eval/attribution.json``（全局）。缺失或损坏返回空字典。
    """
    candidates = ([run_dir / "attribution.json"] if run_dir else []) + [
        EVAL_DIR / "attribution.json"
    ]
    for path in candidates:
        if path is None or not path.exists():
            continue
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
    return {}


def load_records(run_dir: Path) -> list[dict]:
    """读取 run 目录的逐题记录，**按题号去重并保留最后一次结果**。

    为什么必须去重：``records.jsonl`` 是追加写入的，局部重跑（``--ids``）或
    中途被中断后重跑，同一道题会留下多条记录。直接汇总会把题数算多、
    并且用旧结果覆盖新结果。
    """
    latest: dict[str, dict] = {}
    for line in (run_dir / "records.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        latest[str(record.get("id"))] = record
    return [latest[key] for key in sorted(latest)]


def regenerate_report(run_dir: Path) -> int:
    """只根据已有 ``records.jsonl`` 重新生成汇总与报告（不调用模型）。

    用途：局部重跑几道题、或修正判定口径之后，重新出一份一致的报告，
    不必把 66 题整个重跑一遍。
    """
    records = load_records(run_dir)
    meta_path = run_dir / "run_meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    db = meta.get("db", EVAL_DB)
    ukf_path, vector_path = iso_paths(db)
    env_info = {
        "business_db_uri": meta.get("business_db_uri", "-"),
        "ukf_db_path": str(ukf_path),
        "vector_store_path": str(vector_path),
        "token_usage_path": str(run_dir / "token_usage.jsonl"),
        "db_note": f"{db}（MySQL）",
        "db": db,
    }
    summary = summarize(records)
    (run_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    write_run_log(records, run_dir / "run_log.md", summary)
    write_report(summary, records, run_dir / "report.html", env_info,
                 model_name=meta.get("model", ""), attribution=load_attribution(run_dir))
    ov = summary["overall"]
    print(f"报告已重新生成：端到端准确率 {ov['accuracy']}%（{ov['correct']}/{ov['total']}）"
          f" → {run_dir}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="bi-nl2sql 准确性批量评测")
    ap.add_argument("--questions", default=str(EVAL_DIR / "questions.json"))
    ap.add_argument("--db", default="",
                    help="评测业务库名（决定执行器连的库与知识库/向量库隔离路径）；"
                         "留空时用题集里声明的 db，再缺省才用 shop_db")
    ap.add_argument("--out", default="", help="输出目录，默认 data/eval/runs/<时间戳>")
    ap.add_argument("--limit", type=int, default=0, help="只跑前 N 题（冒烟用）")
    ap.add_argument("--ids", default="", help="只跑指定题号，逗号分隔")
    ap.add_argument("--batch-size", type=int, default=11, help="分批大小（用于时间段统计）")
    ap.add_argument("--sleep", type=float, default=0.0, help="每题之间的间隔秒数")
    ap.add_argument("--report-only", default="",
                    help="只根据指定 run 目录里已有的 records.jsonl 重新生成汇总与报告")
    args = ap.parse_args()

    if args.report_only:
        return regenerate_report(Path(args.report_only))

    run_dir = Path(args.out) if args.out else EVAL_DIR / "runs" / datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir.mkdir(parents=True, exist_ok=True)

    # ---- 载入题目 ---- #
    # 先读题集：它自带的 db 声明优先于默认值。跑错库时金标准 SQL 会直接报
    # "Unknown column"，或者更糟 —— 恰好同名的表悄悄比对错数据。
    payload = json.loads(Path(args.questions).read_text(encoding="utf-8"))
    questions = payload["questions"]
    db = args.db or payload.get("db") or EVAL_DB

    # 题集指纹：同一份题改过措辞，准确率就不可比。把版本与哈希写进 run_meta，
    # 基线里才能说清"这个数字对应哪一版题"，避免日后拿 v2 的分数对 v1 的题。
    _q_bytes = Path(args.questions).read_bytes()
    question_set = {
        "path": str(Path(args.questions)),
        "version": payload.get("version", "v1"),
        "sha256": hashlib.sha256(_q_bytes).hexdigest()[:16],
        "count": len(questions),
    }

    env_info = setup_env(run_dir, db)
    print("=" * 76)
    print("bi-nl2sql 准确性评测")
    print("=" * 76)
    for k, v in env_info.items():
        print(f"  {k:20s} = {v}")

    if args.ids:
        wanted = {x.strip() for x in args.ids.split(",") if x.strip()}
        questions = [q for q in questions if q["id"] in wanted]
    if args.limit > 0:
        questions = questions[: args.limit]
    print(f"\n题目数：{len(questions)}")

    # ---- 金标准结果集 ---- #
    print("正在执行金标准 SQL 取得预期结果 ...")
    golden = load_golden(questions, env_info)
    print(f"  金标准全部执行成功，结果行数范围 "
          f"{min(g['row_count'] for g in golden.values())} ~ {max(g['row_count'] for g in golden.values())}")

    # ---- 初始化流水线（真实模型） ---- #
    from src.config.settings import settings
    from src.pipeline import SystemPipeline

    print(f"\n初始化流水线 ... 模型={settings.model.llm_model} "
          f"传输={settings.model.llm_transport} 方言={settings.paths.business_db_dialect}")
    t0 = time.perf_counter()
    pipeline = SystemPipeline(auto_init=True, auto_init_use_llm=False)
    status = pipeline.status()
    print(f"  初始化完成（{time.perf_counter() - t0:.1f}s）：知识 {status.knowledge_active} 条 / "
          f"DAAC 关键词 {status.daac_terms} 个 / 待审核 {status.candidates_pending} 条")

    # ---- 逐题执行 ---- #
    records: list[dict] = []
    records_path = run_dir / "records.jsonl"
    print(f"\n开始逐题评测（分批 {args.batch_size}）...\n")
    for idx, item in enumerate(questions, start=1):
        batch = (idx - 1) // max(1, args.batch_size) + 1
        mark = ""
        t1 = time.perf_counter()
        record = run_one(pipeline, item, golden.get(item["id"], {}), idx, batch)
        records.append(record)

        icon = {"correct": "✅", "wrong_result": "❌", "exec_error": "💥",
                "invalid_sql": "⛔", "no_sql": "🚫"}.get(record["verdict"], "?")
        use = record["usage"]
        print(f"  [{idx:>2}/{len(questions)}] {icon} {record['id']}  "
              f"{record['elapsed_seconds']:>6.2f}s  "
              f"token={use.get('total_tokens', 0):>6}  "
              f"{record['verdict']:<12} {record['question'][:34]}")

        with records_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")

        if args.sleep:
            time.sleep(args.sleep)

    # ---- 汇总与输出 ---- #
    summary = summarize(records)
    (run_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    # golden.json **合并写回**：局部重跑（--ids / --limit）不应把整轮的预期结果擦掉，
    # 否则事后想复核别的题就没有基准可比了。
    golden_path = run_dir / "golden.json"
    merged_golden: dict = {}
    if golden_path.exists():
        try:
            merged_golden = json.loads(golden_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            merged_golden = {}
    merged_golden.update(golden)
    golden_path.write_text(
        json.dumps(merged_golden, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    write_run_log(records, run_dir / "run_log.md", summary)
    write_report(summary, records, run_dir / "report.html", env_info,
                 model_name=settings.model.llm_model, attribution=load_attribution(run_dir))
    # questions 取**目录内累计去重后的题数**，而不是本次执行的题数 ——
    # 否则一次 `--ids E07` 的补跑会把 35 题改写成 1 题。
    all_ids = [r["id"] for r in load_records(run_dir)]
    (run_dir / "run_meta.json").write_text(json.dumps({
        "run_dir": str(run_dir),
        "questions": len(all_ids),
        "last_run_ids": [q["id"] for q in questions],
        "model": settings.model.llm_model,
        "transport": settings.model.llm_transport,
        "dialect": settings.paths.business_db_dialect,
        "business_db_uri": env_info["business_db_uri"],
        "db": env_info["db"],
        "knowledge_active": status.knowledge_active,
        "daac_terms": status.daac_terms,
        "question_set": question_set,
        "finished_at": datetime.now().isoformat(timespec="seconds"),
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    pipeline.close()

    ov = summary["overall"]
    print("\n" + "=" * 76)
    print(f"评测完成：端到端准确率 {ov['accuracy']}%（{ov['correct']}/{ov['total']}）"
          f"｜SQL 产出率 {ov['sql_usable_rate']}%｜执行成功率 {ov['exec_success_rate']}%")
    print(f"token 合计 {summary['cost']['total_tokens']:,}"
          f"（输入 {summary['cost']['prompt_tokens']:,} / 输出 {summary['cost']['completion_tokens']:,}）"
          f"｜总耗时 {summary['cost']['total_wall_seconds']:.0f}s")
    rc = summary.get("recall") or {}
    if rc.get("scored"):
        print(f"表级召回：注入覆盖率 {rc['avg_table_recall']}%"
              f"｜表集全覆盖 {rc['full_recall']}/{rc['scored']}"
              f"｜零命中兜底 {rc['fallback']} 题")
    print(f"输出目录：{run_dir}")
    print("=" * 76)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
