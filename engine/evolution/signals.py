"""信号提取与候选生成（S8 ①②③）。

四类信号，**只有两类能自动变成候选** —— 这个取舍是故意的：

| 信号 | 来源 | 能否自动成候选 |
|---|---|---|
| `repair_success`（换值成功） | `repair_log.action='value_swap'` | ✅ 有确切的 表.列 + 用户说法 + 库中取值 |
| `explicit_correction`（显式纠错） | `lex_audit.action='user_correction'` | ✅ 人工给了答案 |
| `unmatched`（零命中） | `query_trace.hit_entity_ids` 为空 | ❌ 只进复核队列，**不自动造知识** |
| `rewrite`（用户改写） | 相邻两次提问高度相似 | ❌ 只进复核队列 |

后两类之所以不自动成候选：从"没命中"和"换了说法"里猜出该补哪条知识，
本质上是猜。旧系统的教训是——猜出来的知识比没有知识更贵（要花人工去删）。
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select

from db.models import LexAudit, LexEntity, QueryTrace, RepairLog
from db.session import system_session
from engine.evolution.overlay import Change
from telemetry.logger import get_logger

log = get_logger(__name__)

WEIGHTS = {
    "explicit_correction": 1.0,
    "repair_success": 0.7,
    "unmatched": 0.6,
    "rewrite": 0.5,
}
REWRITE_SIMILARITY = 0.8
MIN_SCORE = 0.4


@dataclass
class Signal:
    kind: str
    weight: float
    question: str
    trace_id: str | None = None
    table: str | None = None
    column: str | None = None
    alias: str | None = None
    canonical: str | None = None
    detail: dict[str, Any] = field(default_factory=dict)

    @property
    def key(self) -> tuple[str, str, str]:
        return (self.kind, f"{self.table}.{self.column}", self.alias or "")

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind, "weight": self.weight, "question": self.question,
            "trace_id": self.trace_id, "table": self.table, "column": self.column,
            "alias": self.alias, "canonical": self.canonical, "detail": self.detail,
        }


@dataclass
class Proposal:
    op: str
    entity_type: str
    name: str
    alias: str | None
    score: float
    reason: str

    def to_change(self) -> Change:
        return Change(
            op=self.op, entity_type=self.entity_type, name=self.name,
            alias=self.alias, reason=self.reason, score=self.score,
        )


# --------------------------------------------------------------------------
# 提取
# --------------------------------------------------------------------------
def extract(limit: int = 500) -> list[Signal]:
    signals: list[Signal] = []
    signals.extend(_from_repair_success(limit))
    signals.extend(_from_explicit_corrections(limit))
    signals.extend(_from_unmatched(limit))
    signals.extend(_from_rewrites(limit))
    return signals


def _from_repair_success(limit: int) -> list[Signal]:
    """换值成功 = 用户说法 B 对应库里取值 A，这是一条**被证据支持**的别名。"""
    out: list[Signal] = []
    with system_session() as s:
        rows = s.execute(
            select(RepairLog, QueryTrace)
            .join(QueryTrace, QueryTrace.trace_id == RepairLog.trace_id, isouter=True)
            .where(RepairLog.action == "value_swap", RepairLog.whitelist_hit.is_(True))
            .order_by(RepairLog.id.desc())
            .limit(limit)
        ).all()
    for log_row, trace in rows:
        for change in (log_row.detail or {}).get("changes", []):
            out.append(
                Signal(
                    kind="repair_success",
                    weight=WEIGHTS["repair_success"],
                    question=(trace.question if trace else "") or "",
                    trace_id=log_row.trace_id,
                    table=change.get("table"),
                    column=change.get("column"),
                    alias=change.get("before"),
                    canonical=change.get("after"),
                    detail={"reason": change.get("reason")},
                )
            )
    return out


def _from_explicit_corrections(limit: int) -> list[Signal]:
    """人工纠错：`lex_audit.payload` 里带 table/column/alias，可信度最高。"""
    out: list[Signal] = []
    with system_session() as s:
        rows = s.execute(
            select(LexAudit)
            .where(LexAudit.action == "user_correction")
            .order_by(LexAudit.id.desc())
            .limit(limit)
        ).scalars()
        for row in rows:
            payload = row.payload or {}
            if not payload.get("alias"):
                continue
            out.append(
                Signal(
                    kind="explicit_correction",
                    weight=WEIGHTS["explicit_correction"],
                    question=str(payload.get("question") or ""),
                    trace_id=payload.get("trace_id"),
                    table=payload.get("table"),
                    column=payload.get("column"),
                    alias=payload.get("alias"),
                    canonical=payload.get("canonical"),
                    detail={"actor": row.actor},
                )
            )
    return out


def _from_unmatched(limit: int) -> list[Signal]:
    out: list[Signal] = []
    with system_session() as s:
        rows = s.execute(
            select(QueryTrace)
            .where(QueryTrace.path == "generated")
            .order_by(QueryTrace.id.desc())
            .limit(limit)
        ).scalars()
        for row in rows:
            if row.hit_entity_ids:
                continue
            out.append(
                Signal(
                    kind="unmatched",
                    weight=WEIGHTS["unmatched"],
                    question=row.question,
                    trace_id=row.trace_id,
                    detail={"exec_ok": row.exec_ok},
                )
            )
    return out


def _from_rewrites(limit: int) -> list[Signal]:
    """相邻两次提问高度相似、且前一次没成功 → 用户其实在换说法重问。"""
    from difflib import SequenceMatcher

    with system_session() as s:
        rows = list(
            s.execute(
                select(QueryTrace).order_by(QueryTrace.id.desc()).limit(limit)
            ).scalars()
        )
    rows.reverse()

    out: list[Signal] = []
    for prev, cur in zip(rows, rows[1:]):
        if prev.question == cur.question:
            continue
        ratio = SequenceMatcher(None, prev.question, cur.question).ratio()
        if ratio < REWRITE_SIMILARITY:
            continue
        if prev.exec_ok:
            continue  # 前一次成功了还改写，是追问，不是纠错
        out.append(
            Signal(
                kind="rewrite",
                weight=WEIGHTS["rewrite"],
                question=cur.question,
                trace_id=cur.trace_id,
                detail={"from": prev.question, "similarity": round(ratio, 3)},
            )
        )
    return out


# --------------------------------------------------------------------------
# 打分与候选
# --------------------------------------------------------------------------
def column_weight(table: str, column: str) -> float:
    """值级知识（枚举取值）优先：它们便宜、可验证，且直接决定 WHERE 对不对。"""
    if not (table and column):
        return 0.5
    with system_session() as s:
        exists = s.execute(
            select(LexEntity.id).filter_by(entity_type="value", table_name=table, column_name=column).limit(1)
        ).scalar_one_or_none()
    return 1.0 if exists else 0.8


def score_signals(signals: list[Signal]) -> list[Signal]:
    """score = 权重 × 频次 × 列权重。频次按 (kind, 表.列, 别名) 聚合。"""
    grouped: dict[tuple[str, str, str], list[Signal]] = defaultdict(list)
    for sig in signals:
        grouped[sig.key].append(sig)

    weighted: list[Signal] = []
    for group in grouped.values():
        head = group[0]
        freq = len(group)
        w = column_weight(head.table or "", head.column or "")
        head.detail = {**head.detail, "freq": freq, "column_weight": w}
        head.weight = round(head.weight * freq * w, 3)
        weighted.append(head)
    return sorted(weighted, key=lambda s: (-s.weight, s.key))


def propose(signals: list[Signal], *, min_score: float = MIN_SCORE) -> list[Proposal]:
    """只把两类信号变成候选：换值成功、人工纠错。其余返回空 —— 让人去看。"""
    proposals: list[Proposal] = []
    for sig in score_signals(signals):
        if sig.weight < min_score:
            continue
        if sig.kind not in ("repair_success", "explicit_correction"):
            continue
        if not (sig.alias and sig.canonical and sig.table and sig.column):
            continue
        name = f"{sig.table}.{sig.column}={sig.canonical}"
        proposals.append(
            Proposal(
                op="add_alias",
                entity_type="value",
                name=name,
                alias=sig.alias,
                score=sig.weight,
                reason=f"{sig.kind}：用户说「{sig.alias}」，库中是「{sig.canonical}」",
            )
        )
    return proposals


def write_candidates(proposals: list[Proposal]) -> list[Proposal]:
    """把候选写成 `lex_alias(status='candidate')`。

    🔴 候选别名**不会**进快照（`build_snapshot` 只收 active/validating 别名，S8 验收④）。
    要生效必须走变更集签署。
    """
    from lexicon.store import add_alias

    written: list[Proposal] = []
    with system_session() as s:
        for prop in proposals:
            entity = s.execute(
                select(LexEntity).filter_by(
                    entity_type=prop.entity_type, name=prop.name, scope="shared"
                )
            ).scalar_one_or_none()
            if entity is None:
                log.warning("候选落空：实体不存在 {}（先跑 lexicon bootstrap）", prop.name)
                continue
            already = s.execute(
                select(LexEntity.status).filter_by(
                    entity_type="value", name=prop.name
                )
            ).scalar_one_or_none()
            add_alias(s, entity.id, prop.alias or "", alias_type="value", status="candidate")
            written.append(prop)
            s.add(
                LexAudit(
                    actor="evolution",
                    action="proposal_created",
                    target=f"entity:{entity.id}",
                    payload={"alias": prop.alias, "score": prop.score, "reason": prop.reason,
                             "entity_status": already},
                )
            )
    return written
