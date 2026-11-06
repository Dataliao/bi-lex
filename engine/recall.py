"""检索与对齐（S6）：AC 精确召回 + 向量补召回 + 别名展开 + 值消歧候选。

融合公式（计划 §3.2 S6 ③）：

    score = priority × weight × similarity
    priority: 精确命中 1.0，向量命中 0.6
    weight  : 条目自身权重（业务名 1.0 / 别名 0.95 / 列名 0.9 / 值 0.9 / 表列全名 0.8）
    similarity: 精确命中恒为 1；向量命中用 1 - 余弦距离

排序用 `(-score, entity_id)`，保证**同快照两次检索完全一致**（S6 验收②）——
只要有一处依赖字典顺序或浮点比较顺序，这条就过不去。
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any

from config.settings import settings
from lexicon.ac import Automaton
from lexicon.freshness import factor as freshness_factor
from lexicon.store import SnapshotBundle, load_snapshot
from lexicon.vector import VectorIndex
from telemetry.logger import get_logger

log = get_logger(__name__)

TOP_N = 20
VECTOR_K = 12
PRIORITY_EXACT = 1.0
PRIORITY_VECTOR = 0.6
MIN_VALUE_PATTERN_LEN = 2
CANDIDATE_THRESHOLD = 0.5
MAX_CANDIDATES = 3
EXPAND_RATIO = 0.5  # 联动补入的取值，分数打这个折
EXPAND_MAX_VALUES = 6  # 每列最多补几个取值（枚举列通常 ≤8 个）
MAX_VECTOR_VALUES_PER_COLUMN = 2  # 向量召回的取值每列最多留几个
TIE_MARGIN = 0.05  # 相似度差在 5% 内视为并列，全部作为候选

WEIGHTS = {
    "business_name": 1.0,
    "alias": 0.95,
    "column": 0.9,
    "value": 0.9,
    "full_name": 0.8,
}

_lock = threading.Lock()
_ac_cache: dict[str, Automaton] = {}
_item_cache: dict[str, dict[int, dict[str, Any]]] = {}
_vector_cache: dict[str, VectorIndex] = {}


def _cache_key(bundle: SnapshotBundle) -> str:
    """`snapshot_id + content_hash`。

    🔴 只按 id 缓存会串味：overlay 视图（D6）刻意沿用基线的 id，内容却不同 ——
    回放时拿到基线的索引，整个"候选变更有没有用"就全是假的。
    """
    return f"{bundle.snapshot_id}:{bundle.content_hash}"


def is_overlay(bundle: SnapshotBundle) -> bool:
    """overlay 指纹以 `ov:` 开头（见 `engine/evolution/overlay.py`）。"""
    return str(bundle.content_hash).startswith("ov:")


@dataclass
class RecallHit:
    entity_id: int
    name: str
    entity_type: str
    score: float
    source: str  # exact | vector
    item: dict[str, Any]


@dataclass
class Candidate:
    table: str
    column: str
    value: str
    similarity: float
    freq: int | None = None


@dataclass
class RecallResult:
    snapshot_id: int
    hits: list[RecallHit] = field(default_factory=list)
    candidates: list[Candidate] = field(default_factory=list)
    vector_used: bool = False
    vector_note: str = ""

    @property
    def hit_tables(self) -> list[str]:
        tables: list[str] = []
        for hit in self.hits:
            t = hit.item.get("table")
            if t and t not in tables:
                tables.append(t)
        return tables

    def by_type(self, etype: str) -> list[dict[str, Any]]:
        return [{**h.item, "_score": round(h.score, 3)} for h in self.hits if h.entity_type == etype]


# ----------------------------------------------------------------------
# 索引构建
# ----------------------------------------------------------------------
def _build_index(bundle: SnapshotBundle) -> tuple[Automaton, dict[int, dict[str, Any]]]:
    key = _cache_key(bundle)
    with _lock:
        if key in _ac_cache:
            return _ac_cache[key], _item_cache[key]

        ac = Automaton()
        items: dict[int, dict[str, Any]] = {}

        for bucket, etype in (("terms", "term"), ("values", "value"), ("metrics", "metric"),
                              ("relations", "relation")):
            for item in getattr(bundle, bucket, []) or []:
                items[item["id"]] = {**item, "entity_type": etype}
                for pattern, weight in _patterns(item, etype):
                    ac.add(pattern, weight=weight, entity_id=item["id"], entity_type=etype)

        ac.build()
        _ac_cache[key] = ac
        _item_cache[key] = items
        log.info("检索索引就绪 snapshot={} 条目={}", bundle.snapshot_id, len(items))
        return ac, items


def _patterns(item: dict[str, Any], etype: str) -> list[tuple[str, float]]:
    out: list[tuple[str, float]] = []
    name = item.get("name") or ""
    column = item.get("column") or ""
    table = item.get("table") or ""

    bn = item.get("business_name")
    if bn:
        out.append((bn, WEIGHTS["business_name"]))
    for alias in item.get("aliases") or []:
        if alias:
            out.append((alias, WEIGHTS["alias"]))
    if column:
        out.append((column, WEIGHTS["column"]))
    if table and column:
        out.append((f"{table}.{column}", WEIGHTS["full_name"]))
    if etype == "value":
        value = str((item.get("meta") or {}).get("value") or "")
        # 纯数字的枚举值（1/2/3）进索引只会误伤问题里的数字
        if len(value) >= MIN_VALUE_PATTERN_LEN and not value.isdigit():
            out.append((value, WEIGHTS["value"]))
    if etype == "relation":
        out.clear()  # 关系名是 a.b->c.d 形式，命中它没有意义
    return out


def _vector_index(bundle: SnapshotBundle) -> VectorIndex:
    key = _cache_key(bundle)
    idx = _vector_cache.get(key)
    if idx is None:
        idx = VectorIndex(bundle.snapshot_id)
        idx.ensure(bundle)
        _vector_cache[key] = idx
    return idx


# ----------------------------------------------------------------------
# 召回
# ----------------------------------------------------------------------
def recall(question: str, bundle: SnapshotBundle | None = None, *, use_vector: bool = True) -> RecallResult:
    bundle = bundle or load_snapshot()
    if bundle is None:
        return RecallResult(snapshot_id=-1, vector_note="无快照")

    ac, items = _build_index(bundle)
    scored: dict[int, RecallHit] = {}

    for m in ac.scan(question):
        item = items.get(m.entity_id)
        if item is None:
            continue
        # 时效降权：过期条目仍然命中，只是排序往后（S9：过期即下架会误伤）
        score = PRIORITY_EXACT * m.weight * freshness_factor(item)
        cur = scored.get(m.entity_id)
        if cur is None or score > cur.score:
            scored[m.entity_id] = RecallHit(
                entity_id=m.entity_id,
                name=item.get("name", ""),
                entity_type=m.entity_type,
                score=score,
                source="exact",
                item=item,
            )

    result = RecallResult(snapshot_id=bundle.snapshot_id)

    if use_vector and settings.embedding_model and not is_overlay(bundle):
        idx = _vector_index(bundle)
        result.vector_used = idx.enabled
        result.vector_note = idx.reason
        for hit in idx.query(question, k=VECTOR_K):
            item = items.get(hit.entity_id)
            if item is None:
                continue
            score = PRIORITY_VECTOR * hit.score
            cur = scored.get(hit.entity_id)
            if cur is None:
                scored[hit.entity_id] = RecallHit(
                    entity_id=hit.entity_id,
                    name=item.get("name", ""),
                    entity_type=item["entity_type"],
                    score=score,
                    source="vector",
                    item=item,
                )
            elif score > cur.score:  # 精确命中优先，不被向量覆盖
                cur.score = score

    merged = sorted(scored.values(), key=lambda h: (-h.score, h.entity_id))
    merged = _expand_column_values(merged, bundle, items)
    merged = _limit_value_noise(merged)
    result.hits = merged[:TOP_N]
    result.candidates = _disambiguate(question, bundle, result.hits)
    return result


# ----------------------------------------------------------------------
# 命中联动与噪声抑制
# ----------------------------------------------------------------------
def _expand_column_values(
    hits: list[RecallHit], bundle: SnapshotBundle, items: dict[int, dict[str, Any]],
    *, max_per_column: int = EXPAND_MAX_VALUES,
) -> list[RecallHit]:
    """命中了某一列，就把它的一级取值一起带上（score 打 EXPAND_RATIO 折）。

    用户问「各订单状态」，模型必须知道库里到底有哪几个状态。只给列名不给取值，
    等于让模型猜枚举 —— A01 实测：8 个取值名额被 `quantity=10/5/1/4/2` 占满，
    而真正该给的 `order_status` 六个枚举一个都没进来。
    """
    by_column: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for item in bundle.values:
        by_column.setdefault((item.get("table") or "", item.get("column") or ""), []).append(item)

    seen = {h.entity_id for h in hits}
    extra: list[RecallHit] = []
    for hit in hits:
        if hit.entity_type != "term":
            continue
        key = (hit.item.get("table") or "", hit.item.get("column") or "")
        pool = by_column.get(key)
        if not pool:
            continue
        # 按出现次数降序挑，同频次按值排序 —— 保证同一快照下结果可复现
        pool = sorted(
            pool,
            key=lambda i: (-((i.get("meta") or {}).get("freq") or 0), str((i.get("meta") or {}).get("value") or "")),
        )
        for item in pool[:max_per_column]:
            if item["id"] in seen:
                continue
            seen.add(item["id"])
            full = items.get(item["id"]) or {**item, "entity_type": "value"}
            extra.append(
                RecallHit(
                    entity_id=item["id"], name=full.get("name", ""), entity_type="value",
                    score=round(hit.score * EXPAND_RATIO, 4), source="expand", item=full,
                )
            )
    # 必须重排：补入的取值（0.5 分）要压过无关的向量噪声（0.4 分），
    # 否则它们会排在 TOP_N 之外被截掉 —— 那就等于没补。
    return sorted(hits + extra, key=lambda h: (-h.score, h.entity_id))


def _limit_value_noise(hits: list[RecallHit]) -> list[RecallHit]:
    """向量召回的取值每列最多留 MAX_VECTOR_VALUES_PER_COLUMN 个。

    同一列的枚举值重复召回纯属刷屏：`quantity=10/5/1/4/2` 这种对"各状态件数"
    毫无用处，却挤掉了真正该给的枚举。精确命中与联动补入的不受限。
    """
    seen: dict[tuple[str, str], int] = {}
    out: list[RecallHit] = []
    for hit in hits:
        if hit.entity_type == "value" and hit.source == "vector":
            key = (hit.item.get("table") or "", hit.item.get("column") or "")
            seen[key] = seen.get(key, 0) + 1
            if seen[key] > MAX_VECTOR_VALUES_PER_COLUMN:
                continue
        out.append(hit)
    return out


# ----------------------------------------------------------------------
# 值消歧：返回有限候选，不猜
# ----------------------------------------------------------------------
def _best_window_ratio(question: str, value: str) -> float:
    """在问题里滑动一个与取值等长的窗口，取最相似的片段。

    整句比对会稀释相似度（"黑卡会员有多少人" vs "铂金会员" 只有 0.33），
    而用户实际说的碎片就是那个 4 字词 —— 窗口比对才对得上。
    """
    n = len(value)
    if n == 0 or len(question) < n:
        return SequenceMatcher(None, question, value).ratio()
    best = 0.0
    for i in range(len(question) - n + 1):
        ratio = SequenceMatcher(None, question[i : i + n], value).ratio()
        if ratio > best:
            best = ratio
    return round(best, 3)


def _disambiguate(
    question: str, bundle: SnapshotBundle, hits: list[RecallHit] | None = None
) -> list[Candidate]:
    """问题里出现了"像某个枚举值但又不是"的说法时，返回同列的有限候选。

    判据有两条，缺一不可：
    1. 该列必须**已被问题命中**（出现在 hits 里）。这是为了杀掉字符巧合：
       "各销售渠道下每个二级分类的金额" 与 `pay_method=现金` 相似度也能到 0.5，
       但问题里根本没有"付款/支付"的意思，给出这个候选纯属噪声。
    2. 与该列某个取值的字符相似度 ≥0.5 且 <1（完全相等时 AC 已经命中）。
    只在同一列内比较 —— 跨列比较会把"华东"和"已取消"凑成一对。
    """
    by_column: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for item in bundle.values:
        key = (item.get("table") or "", item.get("column") or "")
        by_column.setdefault(key, []).append(item)

    hit_columns: set[tuple[str, str]] | None = None
    if hits is not None:
        hit_columns = {
            (h.item.get("table") or "", h.item.get("column") or "")
            for h in hits
            if h.entity_type in ("term", "value")
        }

    out: list[Candidate] = []
    for (table, column), items in sorted(by_column.items()):
        if hit_columns is not None and (table, column) not in hit_columns:
            continue
        # 这一列已经在问题里精确出现了，就不该再给候选 —— 用户的需求已经明确
        if any(str((it.get("meta") or {}).get("value") or "") in question for it in items):
            continue

        scored: list[tuple[float, dict[str, Any]]] = []
        for item in items:
            value = str((item.get("meta") or {}).get("value") or "")
            if not value or value in question:
                continue  # 已精确出现，不需要消歧
            ratio = _best_window_ratio(question, value)
            if ratio >= CANDIDATE_THRESHOLD:
                scored.append((ratio, item))
        if not scored:
            continue
        top = max(r for r, _ in scored)
        # 并列不猜：相似度接近的候选全给出来，让模型/人来选。
        # 只取"最优那一个"会把 `黑卡会员` 随机判成青铜或铂金 —— 这正是旧系统 FR-04 要避免的。
        for ratio, item in sorted(scored, key=lambda p: (-p[0], str(p[1]["name"]))):
            if top - ratio > TIE_MARGIN:
                continue
            meta = item.get("meta") or {}
            out.append(
                Candidate(
                    table=table, column=column, value=str(meta.get("value") or ""),
                    similarity=round(ratio, 3), freq=meta.get("freq"),
                )
            )

    out.sort(key=lambda c: (-c.similarity, c.table, c.column, c.value))
    return out[:MAX_CANDIDATES]
