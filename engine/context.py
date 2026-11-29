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

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from config.settings import settings
from lexicon.store import SnapshotBundle, load_snapshot
from telemetry.logger import get_logger

if TYPE_CHECKING:  # 只为类型注解：运行期由函数体内延迟导入，避免与 engine.recall 互相导入
    from engine.recall import RecallResult

log = get_logger(__name__)

MAX_TERM_HITS = 12
MAX_VALUE_HITS = 8
MAX_RELATION_HITS = 8


@dataclass
class DictionaryContext:
    snapshot_id: int
    terms: list[dict[str, Any]] = field(default_factory=list)
    values: list[dict[str, Any]] = field(default_factory=list)
    relations: list[dict[str, Any]] = field(default_factory=list)
    candidates: list[dict[str, Any]] = field(default_factory=list)
    hit_tables: list[str] = field(default_factory=list)
    vector_used: bool = False
    vector_note: str = ""

    @property
    def is_empty(self) -> bool:
        return not (self.terms or self.values or self.relations)


# --------------------------------------------------------------------------
# 召回
# --------------------------------------------------------------------------
def retrieve(
    question: str, bundle: SnapshotBundle | None = None, *, use_vector: bool = True
) -> DictionaryContext:
    """只取上下文（主链路的用法）。

    索引与集合都按 `snapshot_id` 隔离并缓存在进程内：
    切快照 = 换 id = 换索引，不需要重启，也不会读到旧知识（S6 验收④）。
    """
    return recall_context(question, bundle, use_vector=use_vector)[1]


def recall_context(
    question: str, bundle: SnapshotBundle | None = None, *, use_vector: bool = True
) -> tuple[RecallResult, DictionaryContext]:
    """召回一次，同时给出「原始命中」与「裁剪后进 Prompt 的上下文」。

    为什么要有这个双返回版本：测试台既要展示召回池（`hits`），又要展示真正注入的条数
    （`ctx`）。过去它先 `recall()` 再 `retrieve()`（内部又 `recall()`），
    等于每次诊断白跑两遍向量检索 + 两遍词典查询 —— 结果还是一样的。
    """
    from engine.recall import RecallResult, recall

    bundle = bundle or load_snapshot()
    if bundle is None:
        log.warning("词典快照为空，本轮按无词条处理")
        return RecallResult(), DictionaryContext(snapshot_id=-1)

    result = recall(question, bundle, use_vector=use_vector)
    return result, build_context(result, bundle.snapshot_id)


def build_context(result: RecallResult, snapshot_id: int) -> DictionaryContext:
    """把召回结果裁剪成"进 Prompt 的那一份"（每类都有条数上限，见 MAX_*_HITS）。"""
    return DictionaryContext(
        snapshot_id=snapshot_id,
        terms=result.by_type("term")[:MAX_TERM_HITS],
        values=result.by_type("value")[:MAX_VALUE_HITS],
        relations=result.by_type("relation")[:MAX_RELATION_HITS],
        candidates=[
            {
                "table": c.table, "column": c.column, "value": c.value,
                "similarity": c.similarity, "freq": c.freq,
            }
            for c in result.candidates
        ],
        hit_tables=result.hit_tables,
        vector_used=result.vector_used,
        vector_note=result.vector_note,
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

    # 口径规则可能挂在列上，也可能挂在表级条目上（无 column）。
    # 表级条目直接写自己的名字，否则会渲染成 `categories.None：…`。
    rules = []
    for it in ctx.terms + ctx.values:
        rule = it.get("usage_rule")
        if not rule:
            continue
        where = f"{it['table']}.{it['column']}" if it.get("column") else (it.get("name") or "")
        rules.append(f"- {where}：{rule}")

    blocks: list[str] = []
    if facts:
        blocks.append("【字段说明】（这是字段自身的含义，不是整条查询的过滤条件）\n" + "\n".join(facts))
    if value_lines:
        blocks.append("【取值对照】（问题里的说法对应到库里的实际存储值）\n" + "\n".join(value_lines))
    if rel_lines:
        blocks.append("【关联关系】（JOIN 用）\n" + "\n".join(rel_lines))
    if rules:
        blocks.append(
            "【筛选口径】（字段有多个近义列时按此选；只在问题涉及该口径时使用，"
            "不要据此为整条查询追加过滤条件）\n" + "\n".join(rules)
        )
    if ctx.candidates:
        cand = [
            f"- {c['table']}.{c['column']}：最接近的实际取值是 '{c['value']}'"
            + (f"（出现 {c['freq']} 次）" if c.get("freq") else "")
            + f"，相似度 {c['similarity']}"
            for c in ctx.candidates
        ]
        blocks.append(
            "【候选取值】（问题里的说法在库中没有精确匹配。请使用下列实际存储值，不要臆造）\n"
            + "\n".join(cand)
        )
    return "\n\n".join(blocks)
