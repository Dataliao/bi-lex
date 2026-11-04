"""关系候选：三道闸 + 竞争唯一性。

旧系统的教训是**关系结构存在三份残缺副本**（`_fk_out`、只读列的渲染器、LLM 改写后的知识库），
补图修不好渲染层。所以这里的产出只有一份：`relation_candidate` 表 + 快照里的 `relations` 数组，
渲染器、检索、生成三处都从它派生。

三道闸（计划 §3.2 S4，M-02 §7）：
1. **包含度**：子表去重值必须全部出现在父表（孤儿值 >0 一律拒，不做"基本包含"的宽容）；
2. **唯一性互补**：父列必须唯一（`distinct == rows`），子列可重复；
3. **竞争唯一性**：同一子列命中多个父表时**全部丢弃**并告警 —— 宁可少一条边，不可错一条边。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import text

from telemetry.logger import get_logger

log = get_logger(__name__)

VALUE_SAMPLE_LIMIT = 50_000
MIN_INCLUSION = 0.95  # 仅用于命名候选的预筛；孤儿值>0 仍然是硬拒


@dataclass
class RelationEdge:
    child_table: str
    child_column: str
    parent_table: str
    parent_column: str
    kind: str  # fk | inferred
    inclusion_rate: float | None = None
    uniqueness_rate: float | None = None
    orphan_count: int | None = None
    confidence: float | None = None
    gate_result: str = "pass"
    reason: str = ""

    def as_row(self) -> dict[str, Any]:
        return {
            "child_table": self.child_table,
            "child_column": self.child_column,
            "parent_table": self.parent_table,
            "parent_column": self.parent_column,
            "kind": self.kind,
            "inclusion_rate": self.inclusion_rate,
            "uniqueness_rate": self.uniqueness_rate,
            "orphan_count": self.orphan_count,
            "confidence": self.confidence,
            "gate_result": self.gate_result,
            "reason": self.reason,
        }


def _singular(token: str) -> str:
    """够用的英文单数化：categories→category，addresses→address，brands→brand。"""
    t = token.lower()
    if t.endswith("ies") and len(t) > 4:
        return t[:-3] + "y"
    if t.endswith("ses") or t.endswith("xes") or t.endswith("ches") or t.endswith("shes"):
        return t[:-2]
    if t.endswith("s") and not t.endswith("ss"):
        return t[:-1]
    return t


def _distinct_values(conn, table: str, column: str) -> set[str]:
    rows = conn.execute(
        text(
            f"select distinct `{column}` from `{table}` "
            f"where `{column}` is not null limit {VALUE_SAMPLE_LIMIT}"
        )
    ).fetchall()
    return {str(r[0]) for r in rows}


def _row_count(conn, table: str) -> int:
    return int(conn.execute(text(f"select count(*) from `{table}`")).scalar_one())


def infer_relations(conn, tables: dict[str, Any]) -> list[RelationEdge]:
    """返回全部关系候选（含被拒的，带 `gate_result` 与原因，便于逐条复核）。"""
    edges: list[RelationEdge] = []
    seen: set[tuple[str, str, str, str]] = set()

    # ① 库内显式外键：直接采信
    for tname, table in tables.items():
        for fk in table.foreign_keys:
            key = (tname, fk["column"], fk["ref_table"], fk["ref_column"])
            if key in seen:
                continue
            seen.add(key)
            edges.append(
                RelationEdge(
                    child_table=tname, child_column=fk["column"],
                    parent_table=fk["ref_table"], parent_column=fk["ref_column"],
                    kind="fk", confidence=1.0, reason="库内显式外键，无需推断",
                )
            )

    # ② 命名候选：xxx_id → 同名主键 / 同名单数表名的主键
    pk_of = {t: (tables[t].primary_key[0] if tables[t].primary_key else None) for t in tables}
    candidates: list[tuple[str, str, str, str]] = []
    for tname, table in tables.items():
        for col in table.columns:
            if not col.name.endswith("_id"):
                continue
            token = col.name[:-3]
            for pname, pcol in pk_of.items():
                if pname == tname or not pcol:
                    continue
                matches = (
                    pcol == col.name
                    or _singular(pname) == token
                    or _singular(pname) == _singular(token)
                )
                if matches:
                    key = (tname, col.name, pname, pcol)
                    if key not in seen and key not in [(c[0], c[1], c[2], c[3]) for c in candidates]:
                        candidates.append(key)

    # ③ 逐条过闸
    passed: dict[tuple[str, str], list[RelationEdge]] = {}
    cache: dict[tuple[str, str], set[str]] = {}

    for c_table, c_col, p_table, p_col in candidates:
        edge = _evaluate(conn, c_table, c_col, p_table, p_col, cache)
        edges.append(edge)
        if edge.gate_result == "pass":
            passed.setdefault((c_table, c_col), []).append(edge)

    # ④ 竞争唯一性：一个子列命中多个父表 → 全弃
    for (c_table, c_col), group in passed.items():
        if len(group) > 1:
            parents = [f"{e.parent_table}.{e.parent_column}" for e in group]
            log.warning("关系候选有 {} 个父表，全部弃用：{}.{} → {}", len(group), c_table, c_col, parents)
            for e in group:
                e.gate_result = "ambiguous"
                e.confidence = None
                e.reason = f"竞争唯一性不满足：同时命中 {parents}，全弃"

    return edges


def judge(
    *,
    child_values: set[str],
    parent_values: set[str],
    parent_rows: int,
    c_table: str,
    c_col: str,
    p_table: str,
    p_col: str,
) -> RelationEdge:
    """纯判定：输入两个取值集合，输出过闸结论。抽出来是为了能不连库直接测三道闸。"""
    if not child_values:
        return RelationEdge(
            c_table, c_col, p_table, p_col, "inferred", gate_result="rejected",
            reason="子列无有效取值（distinct=0），无从判断",
        )

    orphan = child_values - parent_values
    inclusion = round(len(child_values & parent_values) / len(child_values), 5)
    uniqueness = round(len(parent_values) / parent_rows, 5) if parent_rows else 0.0

    if orphan:
        return RelationEdge(
            c_table, c_col, p_table, p_col, "inferred", inclusion, uniqueness,
            len(orphan), gate_result="rejected",
            reason=f"孤儿值 {len(orphan)} 个（包含度 {inclusion:.2%}），拒绝建边",
        )
    if uniqueness < 0.999:
        return RelationEdge(
            c_table, c_col, p_table, p_col, "inferred", inclusion, uniqueness, 0,
            gate_result="rejected",
            reason=f"父列不唯一（唯一率 {uniqueness:.4f}），这不是主键",
        )

    confidence = round(0.8 * inclusion * uniqueness, 4)  # f_base(naming)=0.8
    return RelationEdge(
        c_table, c_col, p_table, p_col, "inferred", inclusion, uniqueness, 0,
        confidence=confidence,
        reason=f"命名+取值双证：包含度 {inclusion:.2%}、父列唯一率 {uniqueness:.2%}",
    )


def _evaluate(conn, c_table, c_col, p_table, p_col, cache) -> RelationEdge:
    key_c = (c_table, c_col)
    if key_c not in cache:
        cache[key_c] = _distinct_values(conn, c_table, c_col)
    key_p = (p_table, p_col)
    if key_p not in cache:
        cache[key_p] = _distinct_values(conn, p_table, p_col)

    return judge(
        child_values=cache[key_c],
        parent_values=cache[key_p],
        parent_rows=_row_count(conn, p_table),
        c_table=c_table, c_col=c_col, p_table=p_table, p_col=p_col,
    )


def to_graph(edges: list[RelationEdge]) -> dict[str, list[dict[str, str]]]:
    """供渲染层用的邻接表（只含通过闸的边）。**唯一**的关系来源。"""
    graph: dict[str, list[dict[str, str]]] = {}
    for e in edges:
        if e.gate_result != "pass":
            continue
        graph.setdefault(e.child_table, []).append(
            {
                "column": e.child_column,
                "ref_table": e.parent_table,
                "ref_column": e.parent_column,
                "kind": e.kind,
            }
        )
    return graph


def summarize(edges: list[RelationEdge]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for e in edges:
        counts[e.gate_result] = counts.get(e.gate_result, 0) + 1
    counts["total"] = len(edges)
    counts["fk"] = sum(1 for e in edges if e.kind == "fk")
    return counts


__all__ = ["RelationEdge", "infer_relations", "to_graph", "summarize", "MIN_INCLUSION"]
