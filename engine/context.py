"""上下文装配：词典召回 + Schema 渲染。

三条来自旧系统的教训直接写进这里：
1. **不当整库注释搬运工**：Schema 块只放结构（表/列/类型/PK/FK），注释一律进"命中条目说明区"，
   而且只放**召回命中**的那几条。整库铺注释 = 让模型把列口径当查询口径（C1，净 −5）。
2. **体量闸门不能砍**：整库字符数低于阈值时整库注入（C6）。business_v2 只有 2.4k 字符，
   裁一次就丢一张表。
3. **口径区与事实区分开渲染**：`usage_rule` 进口径区，`biz_desc` 进说明区。
   S2 阶段 usage_rule 一律为空 —— 冷启动不生产规则，只搬事实。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from config.settings import settings
from lexicon.store import SnapshotBundle, load_snapshot
from telemetry.logger import get_logger

log = get_logger(__name__)

MAX_TERM_HITS = 12
MAX_VALUE_HITS = 8
MAX_RELATION_HITS = 8
MAX_ENTITIES = 30

_CJK = re.compile(r"[\u4e00-\u9fff]+")
_ASCII_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


@dataclass
class DictionaryContext:
    snapshot_id: int
    terms: list[dict[str, Any]] = field(default_factory=list)
    values: list[dict[str, Any]] = field(default_factory=list)
    relations: list[dict[str, Any]] = field(default_factory=list)
    hit_tables: list[str] = field(default_factory=list)

    @property
    def is_empty(self) -> bool:
        return not (self.terms or self.values or self.relations)


# --------------------------------------------------------------------------
# 召回
# --------------------------------------------------------------------------
def _ngrams(text: str) -> set[str]:
    """中文按 2-gram 切，英文/标识符按整词切。够用且不引入分词依赖。"""
    grams: set[str] = set()
    for seg in _CJK.findall(text or ""):
        grams.update(seg[i : i + 2] for i in range(len(seg) - 1))
        if len(seg) == 1:
            grams.add(seg)
    grams.update(w.lower() for w in _ASCII_WORD.findall(text or ""))
    return grams


def _entity_text(item: dict[str, Any]) -> str:
    parts = [
        item.get("name") or "",
        item.get("business_name") or "",
        item.get("biz_desc") or "",
        item.get("column") or "",
        item.get("table") or "",
        *(item.get("aliases") or []),
    ]
    return " ".join(p for p in parts if p)


def _score(question_grams: set[str], item: dict[str, Any]) -> float:
    grams = _ngrams(_entity_text(item))
    if not grams:
        return 0.0
    overlap = question_grams & grams
    return len(overlap) / (len(grams) ** 0.5)


def retrieve(question: str, bundle: SnapshotBundle | None = None) -> DictionaryContext:
    bundle = bundle or load_snapshot()
    if bundle is None:
        log.warning("词典快照为空，本轮按无词条处理")
        return DictionaryContext(snapshot_id=-1)

    q_grams = _ngrams(question)

    def ranked(items: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
        scored = [(s, it) for it in items if (s := _score(q_grams, it)) > 0]
        scored.sort(key=lambda pair: (-pair[0], pair[1]["name"]))
        return [{**it, "_score": round(s, 3)} for s, it in scored[:limit]]

    terms = ranked(bundle.terms, MAX_TERM_HITS)
    values = ranked(bundle.values, MAX_VALUE_HITS)
    relations = ranked(bundle.relations, MAX_RELATION_HITS)

    hit_tables: list[str] = []
    for it in terms + values:
        t = it.get("table")
        if t and t not in hit_tables:
            hit_tables.append(t)

    return DictionaryContext(
        snapshot_id=bundle.snapshot_id,
        terms=terms[: MAX_ENTITIES // 2],
        values=values,
        relations=relations,
        hit_tables=hit_tables,
    )


# --------------------------------------------------------------------------
# 渲染
# --------------------------------------------------------------------------
def render_schema(schema: dict[str, Any], ctx: DictionaryContext | None = None) -> str:
    """结构块。含体量闸门（C6）：

    - 阈值 <0  → 从不裁剪
    - 阈值 =0  → 总是裁剪
    - 阈值 >0  → 整库字符数 < 阈值时整库注入，否则按召回表裁剪
    - 召回为空 → 兜底整库（宁可多给，不可漏表）

    关系只从 `schema["relations"]` 读 —— 那是**唯一**的关系来源（旧系统的病根是三份副本）。
    """
    tables = schema.get("tables", [])
    relations = _relation_index(schema)
    full = _render_tables(tables, relations)
    threshold = settings.schema_prune_min_chars

    if threshold < 0:
        return full
    if threshold > 0 and len(full) < threshold:
        return full
    if ctx is None or not ctx.hit_tables:
        log.info("召回为空，兜底整库注入（{} 张表）", len(tables))
        return full

    pruned = _prune(tables, ctx.hit_tables, relations)
    log.info("Schema 裁剪：{} 张 → {} 张（整库 {} 字符 ≥ 阈值 {}）",
             len(tables), len(pruned), len(full), threshold)
    return _render_tables(pruned, relations)


def _relation_index(schema: dict[str, Any]) -> dict[str, list[dict[str, str]]]:
    """子表 → 出边列表。兼容两处来源（快照 relations / 旧格式表内 foreign_keys），合并去重。"""
    index: dict[str, list[dict[str, str]]] = {}
    seen: set[tuple[str, str, str, str]] = set()

    for rel in schema.get("relations", []):
        key = (rel["child_table"], rel["child_column"], rel["parent_table"], rel["parent_column"])
        if key in seen:
            continue
        seen.add(key)
        index.setdefault(rel["child_table"], []).append(
            {
                "column": rel["child_column"],
                "ref_table": rel["parent_table"],
                "ref_column": rel["parent_column"],
                "kind": rel.get("kind", "fk"),
            }
        )

    for table in schema.get("tables", []):
        for fk in table.get("foreign_keys", []) or []:
            key = (table["name"], fk["column"], fk["ref_table"], fk["ref_column"])
            if key in seen:
                continue
            seen.add(key)
            index.setdefault(table["name"], []).append(
                {
                    "column": fk["column"],
                    "ref_table": fk["ref_table"],
                    "ref_column": fk["ref_column"],
                    "kind": "fk",
                }
            )
    for edges in index.values():
        edges.sort(key=lambda e: e["column"])
    return index


def _prune(
    tables: list[dict[str, Any]],
    hit_tables: list[str],
    relations: dict[str, list[dict[str, str]]],
) -> list[dict[str, Any]]:
    """命中表 ∪ 外键出边父表。只做出边 —— 双向一跳能覆盖 60% 全库。"""
    wanted = set(hit_tables)
    for name in list(wanted):
        for edge in relations.get(name, []):
            wanted.add(edge["ref_table"])
    return [t for t in tables if t["name"] in wanted]


def _render_tables(
    tables: list[dict[str, Any]], relations: dict[str, list[dict[str, str]]] | None = None
) -> str:
    """结构块：表名/注释/行数 + 列名/类型/PK/FK 标记。

    ⚠️ 这里**不渲染列注释**。整库铺注释会让模型把列口径当查询口径（旧系统净 −5，C1）。
    注释只以"命中条目"形式进 `render_dictionary` 的字段说明区。
    """
    relations = relations or {}
    lines: list[str] = ["【可用表结构】"]
    for t in tables:
        lines.append(f"\n{t['name']}（{t.get('comment') or '—'}，约 {t.get('rows')} 行）")
        fk_cols = {e["column"]: e for e in relations.get(t["name"], [])}
        pk_cols = set(t.get("primary_key") or [])
        for c in t.get("columns", []):
            marks = []
            if c["name"] in pk_cols:
                marks.append("PK")
            if c["name"] in fk_cols:
                edge = fk_cols[c["name"]]
                tag = "" if edge.get("kind") == "fk" else ",推断"
                marks.append(f"FK→{edge['ref_table']}.{edge['ref_column']}{tag}")
            suffix = f"  [{', '.join(marks)}]" if marks else ""
            lines.append(f"  {c['name']} {c['type']}{suffix}")
    return "\n".join(lines)


def render_dictionary(ctx: DictionaryContext) -> str:
    """命中条目说明区（事实）+ 口径区（规则）。两区物理分开，不混排。"""
    if ctx.is_empty:
        return ""

    facts: list[str] = []
    for it in ctx.terms:
        desc = it.get("biz_desc") or ""
        bn = it.get("business_name") or ""
        label = f"{it['name']} = {bn}" if bn else it["name"]
        facts.append(f"- {label}：{desc}" if desc else f"- {label}")

    value_lines: list[str] = []
    for it in ctx.values:
        meta = it.get("meta") or {}
        label = it.get("biz_desc") or ""
        value_lines.append(
            f"- {it['table']}.{it['column']} = '{meta.get('value', '')}'"
            + (f"（{label}）" if label else "")
            + (f"，出现 {meta['freq']} 次" if meta.get("freq") else "")
        )

    rel_lines: list[str] = []
    for it in ctx.relations:
        meta = it.get("meta") or {}
        child, parent = meta.get("child"), meta.get("parent")
        if child and parent:
            rel_lines.append(f"- {child[0]}.{child[1]} = {parent[0]}.{parent[1]}")

    rules = [f"- {it['table']}.{it['column']}：{it['usage_rule']}"
             for it in ctx.terms + ctx.values if it.get("usage_rule")]

    blocks: list[str] = []
    if facts:
        blocks.append("【字段说明】（这是字段自身的含义，不是整条查询的过滤条件）\n" + "\n".join(facts))
    if value_lines:
        blocks.append("【取值对照】（问题里的说法对应到库里的实际存储值）\n" + "\n".join(value_lines))
    if rel_lines:
        blocks.append("【关联关系】（JOIN 用）\n" + "\n".join(rel_lines))
    if rules:
        blocks.append("【筛选口径】（只有问题明确提到时才使用）\n" + "\n".join(rules))
    return "\n\n".join(blocks)
