"""链路诊断：把单题的每一环摊开看，不追求统计，只回答"链路哪一环断了"。

用法：
    python tools/diagnose_chain.py --ids A01 B04 E07

每题输出：召回明细 → 裁剪前后表集合 → 知识送达率 → Prompt 体量 → 生成 → 守卫
→ 执行 → 判定差异 → 修复动作。

三个专用探针（这是这个工具存在的理由，普通回放看不到）：
1. **漏表**：金标准用的表有没有全部注进 Prompt（旧系统三表以上断崖的根因）
2. **知识送达率**：金标准涉及的列，有多少条词典条目真的进了 Prompt
3. **口径污染**：`usage_hint` 有没有漏进 Prompt（C1 约束的守卫）
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import sqlglot
from sqlglot import exp

ROOT = Path(__file__).resolve().parent.parent
# ⚠️ 必须**强制**放到 sys.path[0]：包名 `profile` 与标准库 `profile.py` 同名，
# 只要 ROOT 不在最前，stdlib 的那个会先命中，报错还是误导性的
# "No module named 'profile.service'; 'profile' is not a package"。
if str(ROOT) in sys.path:
    sys.path.remove(str(ROOT))
sys.path.insert(0, str(ROOT))

from config.settings import settings  # noqa: E402
from engine import guard  # noqa: E402
from engine.execute import execute  # noqa: E402
from engine.context import render_dictionary, render_schema, retrieve  # noqa: E402
from engine.generate import build_messages, measure_layers  # noqa: E402
from engine.normalize import extract_time_range, question_hash, render_time_block, unit_hints  # noqa: E402
from engine.pipeline import answer  # noqa: E402
from engine.recall import recall  # noqa: E402
from engine.replay import _same_result, load_gold  # noqa: E402
from profile.service import get_schema  # noqa: E402
from lexicon.store import current_snapshot_id, load_snapshot  # noqa: E402


def _tables_in(sql: str) -> set[str]:
    try:
        tree = sqlglot.parse_one(sql, read="mysql")
    except Exception:  # noqa: BLE001
        return set()
    return {t.name for t in tree.find_all(exp.Table) if t.name}


def _columns_in(sql: str) -> set[tuple[str, str]]:
    """(真实表名, 列)。

    🔴 必须先把 `o.order_status` 里的别名 `o` 映射回 `orders`：金标准 SQL 一律带别名，
    直接拿 `col.table` 当表名会让"知识送达率"恒为 0 —— 这个假 0 比真 0 更有害。
    """
    try:
        tree = sqlglot.parse_one(sql, read="mysql")
    except Exception:  # noqa: BLE001
        return set()
    alias_map: dict[str, str] = {}
    for t in tree.find_all(exp.Table):
        if t.name:
            alias_map[t.alias_or_name] = t.name
            alias_map[t.name] = t.name
    tables = {t.name for t in tree.find_all(exp.Table) if t.name}
    only = next(iter(tables)) if len(tables) == 1 else "?"
    out: set[tuple[str, str]] = set()
    for col in tree.find_all(exp.Column):
        real = alias_map.get(col.table, col.table or only)
        out.add((real, col.name))
    return out


def _num(value: Any) -> Decimal | None:
    """把 "45.04%"、"-1,234.00" 这类展示格式归一成数值。归一不了返回 None。"""
    if isinstance(value, (int, float, Decimal)):
        return Decimal(str(value)).normalize()
    text = str(value).strip().replace(",", "").replace("，", "").rstrip("%").strip()
    if not text:
        return None
    try:
        return Decimal(text).normalize()
    except InvalidOperation:
        return None


def _loose_equal(a: list[list[Any]], b: list[list[Any]]) -> bool:
    """逐格数值等价（不比较展示格式）。用来识别"模型对了、只是带了 %"。"""
    def norm(rows: list[list[Any]]) -> Counter:
        out: Counter = Counter()
        for row in rows:
            out[tuple(f"n:{_num(v)}" if _num(v) is not None else f"s:{str(v).strip()}" for v in row)] += 1
        return out

    return norm(a) == norm(b)


def _key_columns(schema: dict[str, Any]) -> set[tuple[str, str]]:
    """主键 + 关系两端。这些列的知识就是"用来 JOIN"，不该算进知识送达率。"""
    out: set[tuple[str, str]] = set()
    for table in schema.get("tables", []):
        for col in table.get("primary_key") or []:
            out.add((table["name"], col))
    for rel in schema.get("relations", []):
        out.add((rel["child_table"], rel["child_column"]))
        out.add((rel["parent_table"], rel["parent_column"]))
    return out


def _preflight(bundle, schema: dict[str, Any]) -> list[str]:
    lines = ["## 0. 前置状态", ""]
    lines.append(f"- 词典快照：id={bundle.snapshot_id}，条目 {bundle.entity_count}（术语 {len(bundle.terms)} / 取值 {len(bundle.values)} / 关系 {len(bundle.relations)} / 指标 {len(bundle.metrics)}）")
    lines.append(f"- 快照指纹：`{bundle.content_hash}`，别名 {bundle.alias_count} 条")
    lines.append(f"- 画像：{len(schema.get('tables', []))} 表 / {sum(len(t['columns']) for t in schema['tables'])} 列 / {len(schema.get('relations', []))} 关系")
    lines.append(f"- 体量闸门：`SCHEMA_PRUNE_MIN_CHARS={settings.schema_prune_min_chars}`（0=总是裁剪 / -1=从不裁剪）")
    lines.append(f"- 模型：`{settings.llm_model}`，temperature={settings.llm_temperature}")
    lines.append("")
    return lines


def _diagnose_one(
    qid: str, question: str, gold_sql: str, *, bundle, schema: dict[str, Any], allowed: set[str]
) -> dict[str, Any]:
    out: list[str] = []
    flags: list[str] = []

    # ---------- 1. 归一化 ----------
    tr = extract_time_range(question, date.today())
    hints = unit_hints(question)
    out.append("### 1. 归一化")
    out.append(f"- 指纹 `{question_hash(question)[:16]}`")
    out.append(f"- 相对时间：{f'{tr.label} → {tr.readable()}' if tr else '无'}")
    out.append(f"- 量词换算提示：{hints or '无'}")
    out.append(f"- 时间块是否注入：{'是（会占 Prompt）' if render_time_block(question) else '否（题目不含时间词）'}")
    out.append("")

    # ---------- 2. 召回 ----------
    result = recall(question, bundle, use_vector=True)
    ctx = retrieve(question, bundle)
    out.append("### 2. 召回")
    out.append(f"- 向量：used={result.vector_used}　备注={result.vector_note or '—'}")
    out.append(f"- 命中实体：{len(result.hits)} 条；融合后进 Prompt：术语 {len(ctx.terms)} / 取值 {len(ctx.values)} / 关系 {len(ctx.relations)}")
    if result.hits:
        out.append("")
        out.append("| # | 分数 | 来源 | 实体 | 表.列 | 业务名 |")
        out.append("|---|---|---|---|---|---|")
        for i, hit in enumerate(result.hits[:14], 1):
            item = hit.item
            out.append(
                f"| {i} | {hit.score:.2f} | {hit.source} | `{item['name']}` | "
                f"{(item.get('table') or '-')}.{item.get('column') or '-'} | {item.get('business_name') or '—'} |"
            )
    if ctx.candidates:
        out.append("")
        out.append("**候选取值（值不精确匹配时给模型的选择）**")
        for c in ctx.candidates:
            out.append(f"- `{c['table']}.{c['column']}` → `{c['value']}`（相似度 {c['similarity']}，出现 {c['freq']} 次）")
    out.append("")

    # ---------- 3. 裁剪 ----------
    full_block = render_schema(schema, None)
    injected_block = render_schema(schema, ctx)
    all_tables = [t["name"] for t in schema["tables"]]
    injected = [t for t in all_tables if t in injected_block]
    dropped = [t for t in all_tables if t not in injected]
    gold_tables = _tables_in(gold_sql)
    missing = sorted(gold_tables - set(injected))

    pruned = len(injected) < len(all_tables)
    out.append("### 3. Schema 裁剪")
    out.append(f"- 整库结构块 {len(full_block)} 字符；实际注入 {len(injected_block)} 字符")
    out.append(f"- 闸门：{'触发裁剪' if pruned else '未裁剪（整库注入）'}　注入 {len(injected)}/{len(all_tables)} 张表")
    if dropped:
        out.append(f"- 被裁掉：{', '.join(dropped)}")
    out.append(f"- 金标准用到：{', '.join(sorted(gold_tables)) or '（解析失败）'}")
    if missing:
        out.append(f"- 🔴 **漏表**：{', '.join(missing)}")
        flags.append(f"漏表 {missing}")
    else:
        out.append("- 漏表：无")
    out.append("")

    # ---------- 4. 知识送达 ----------
    gold_cols = _columns_in(gold_sql)
    sent_names: set[str] = set()
    for item in ctx.terms + ctx.values:
        col = item.get("column")
        table = item.get("table")
        if col:
            sent_names.add(f"{table}.{col}" if table else col)
    key_cols = _key_columns(schema)
    wanted_all = {f"{t}.{c}" if t != "?" else c for t, c in gold_cols}
    # 连接键（PK/FK）不进分母：它们的知识就是"拿来 JOIN"，没有业务别名可送
    wanted = {w for w in wanted_all if tuple(w.split(".", 1)) not in key_cols} or wanted_all
    covered = {w for w in wanted if w in sent_names}
    rate = round(len(covered) / len(wanted), 3) if wanted else 1.0

    out.append("### 4. 知识送达")
    out.append(
        f"- 金标准涉及 {len(wanted_all)} 个列（其中 {len(wanted_all) - len(wanted)} 个是连接键，不计），"
        f"业务列 {len(wanted)} 个里有 {len(covered)} 个的词典条目进了 Prompt（送达率 **{rate:.0%}**）"
    )
    lacking = sorted(wanted - covered)
    if lacking:
        out.append(f"- 未送达：{', '.join(lacking)}")
    out.append("")

    dict_block = render_dictionary(ctx)
    polluted = [w for w in ("仅统计", "只统计", "不含", "口径") if w in dict_block]
    out.append(f"- 口径污染检查：{'🔴 发现 ' + str(polluted) if polluted else '干净（usage_hint 未进 Prompt）'}")
    if polluted:
        flags.append(f"口径污染 {polluted}")
    out.append("")

    # ---------- 5. Prompt ----------
    messages = build_messages(question, schema, ctx)
    layers = measure_layers(messages)
    total_chars = sum(len(m["content"]) for m in messages)
    out.append("### 5. Prompt 体量（字符）")
    out.append(f"- 合计 **{total_chars}**")
    for k, v in layers.items():
        out.append(f"  - {k}: {v}")
    out.append("")

    # ---------- 6~9. 真实链路 ----------
    ans = answer(question)
    out.append("### 6. 生成与执行")
    out.append(f"- 路径：`{ans.path}`　耗时 {ans.latency_ms}ms　token in/out = {ans.token_in}/{ans.token_out}")
    out.append(f"- 修复次数：{ans.repair_count}")
    for r in ans.repairs:
        out.append(f"  - #{r['attempt']} {r['error_type']} → {r['action']}" + (f"（{r.get('detail')}）" if r.get("detail") else ""))
    out.append("")
    out.append("**生成的 SQL**")
    out.append("```sql")
    out.append((ans.sql or "（空）").strip())
    out.append("```")
    out.append("")
    out.append("**金标准 SQL**")
    out.append("```sql")
    out.append(gold_sql.strip())
    out.append("```")
    out.append("")

    out.append("### 7. 守卫与执行")
    checked = guard.check(ans.sql, allowed)
    out.append(f"- 守卫：{'通过' if checked.ok else '拦截：' + (checked.error or '')}")
    out.append(f"- 执行：{'成功' if ans.exec_ok else '失败：' + str(ans.error_type)}　行数 {len(ans.rows)}　列 {ans.columns}")
    if ans.error_message:
        out.append(f"- 错误原文：{ans.error_message[:200]}")
    out.append("")

    out.append("### 8. 判定")
    strict_ok = bool(ans.exec_ok and _same_result(ans.sql, gold_sql, allowed))
    verdict = "exec_failed" if not ans.exec_ok else ("correct" if strict_ok else "wrong")
    out.append(f"- 结论：**{verdict}**")
    if verdict == "wrong":
        gold_res = execute(gold_sql)
        if gold_res.ok and _loose_equal(ans.rows, gold_res.rows):
            out.append(
                "- ⚠️ **仅展示格式差异**：去掉 `%`、千分位后逐格数值一致。"
                "判定器按严格口径记 wrong —— 这是口径问题，不是模型的语义错误。"
            )
            flags.append("仅展示格式差异（数值等价）")
    gen_cols = _columns_in(ans.sql)
    if len(gen_cols) != len(gold_cols):
        out.append(f"- 输出列数：生成 {len(gen_cols)} vs 金标准 {len(gold_cols)}")
    if verdict == "wrong" and ans.exec_ok:
        out.append("- 差异诊断：")
        if gen_cols - gold_cols:
            out.append(f"  - 多出的列/条件：{sorted(gen_cols - gold_cols)[:6]}")
        if gold_cols - gen_cols:
            out.append(f"  - 缺失的列/条件：{sorted(gold_cols - gen_cols)[:6]}")
        if _tables_in(ans.sql) != gold_tables:
            out.append(f"  - 表差异：生成 {sorted(_tables_in(ans.sql))} vs 金标准 {sorted(gold_tables)}")
    out.append("")

    return {
        "qid": qid,
        "out": out,
        "verdict": verdict,
        "flags": flags,
        "table_recall": rate,
        "pruned": pruned,
        "missing_tables": missing,
        "knowledge_rate": rate,
        "token": ans.token_in + ans.token_out,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", nargs="+", required=True)
    ap.add_argument("--out", default="data/diagnose")
    args = ap.parse_args()

    bundle = load_snapshot()
    if bundle is None:
        print("词典快照为空，先跑 lexicon bootstrap")
        return 1
    schema = get_schema()
    allowed = guard.allowed_tables(schema)
    golds = {g.qid: g for g in load_gold(args.ids)}
    missing = [i for i in args.ids if i not in golds]
    if missing:
        print(f"题号不存在：{missing}")
        return 1

    lines = [f"# 链路诊断报告（{datetime.now():%Y-%m-%d %H:%M}）", ""]
    lines += _preflight(bundle, schema)

    results: list[dict[str, Any]] = []
    for qid in args.ids:
        g = golds[qid]
        lines.append(f"## {qid}　{g.question}")
        lines.append("")
        r = _diagnose_one(qid, g.question, g.gold_sql, bundle=bundle, schema=schema, allowed=allowed)
        lines += r["out"]
        lines.append("---")
        lines.append("")
        results.append(r)
        print(f"[{qid}] {r['verdict']} 知识送达 {r['knowledge_rate']:.0%} 漏表 {r['missing_tables']}", flush=True)

    # 汇总
    lines.append("## 汇总")
    lines.append("")
    lines.append("| 题号 | 判定 | 知识送达率 | 裁剪 | 漏表 | token |")
    lines.append("|---|---|---|---|---|---|")
    for r in results:
        lines.append(
            f"| {r['qid']} | {r['verdict']} | {r['knowledge_rate']:.0%} | "
            f"{'是' if r['pruned'] else '否'} | {', '.join(r['missing_tables']) or '—'} | {r['token']} |"
        )
    lines.append("")
    all_flags = [(r["qid"], f) for r in results for f in r["flags"]]
    if all_flags:
        lines.append("**异常标记**")
        for qid, flag in all_flags:
            lines.append(f"- {qid}：{flag}")
    else:
        lines.append("**异常标记**：无")

    out_dir = ROOT / args.out
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"chain_{datetime.now():%Y%m%d_%H%M%S}.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    print(f"\n报告：{path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
