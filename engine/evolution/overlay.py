"""Overlay：把"候选变更"叠加到基线快照上，得到一个**只在内存里存在**的视图（D6）。

为什么不在数据库里造候选快照：
验证中的知识一旦进了正式快照，就会通过 `lex_pointer` 立刻影响线上问答 ——
"正在验证"和"已经生效"必须是两件事。所以回放期间只合成内存视图，落盘只写 `replay_run`。

代价是"回放装配"与"在线装配"成了两套代码，所以必须有一条等价性测试：
**空变更集 overlay(base, []) 的召回结果必须与 base 逐项相同**（S8 验收⑤）。
"""

from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

from lexicon.store import SNAPSHOT_SCHEMA_VERSION, SnapshotBundle
from telemetry.logger import get_logger

log = get_logger(__name__)

BUCKETS = {"term": "terms", "value": "values", "metric": "metrics", "relation": "relations"}

OPS = ("add_alias", "add_entity", "update_desc", "deprecate", "add_metric")


@dataclass
class Change:
    """一条候选变更。字段刻意与 `lex_entity` 对齐，签核时可以直接落库。"""

    op: str
    entity_type: str
    name: str
    alias: str | None = None
    payload: dict[str, Any] = field(default_factory=dict)
    reason: str = ""
    score: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "op": self.op, "entity_type": self.entity_type, "name": self.name,
            "alias": self.alias, "payload": self.payload, "reason": self.reason,
            "score": self.score,
        }

    @staticmethod
    def from_dict(d: dict[str, Any]) -> "Change":
        return Change(
            op=d["op"], entity_type=d["entity_type"], name=d["name"],
            alias=d.get("alias"), payload=d.get("payload") or {},
            reason=d.get("reason", ""), score=float(d.get("score") or 0.0),
        )


def _bucket_items(bundle: SnapshotBundle) -> dict[str, dict[str, dict[str, Any]]]:
    """name → item。同名多条时用 `name#id` 兜底，保证不互相覆盖。"""
    out: dict[str, dict[str, dict[str, Any]]] = {b: {} for b in BUCKETS.values()}
    for entity_type, bucket in BUCKETS.items():
        for item in getattr(bundle, bucket):
            key = item["name"]
            if key in out[bucket]:
                key = f"{key}#{item['id']}"
            out[bucket][key] = copy.deepcopy(item)
    return out


def _fingerprint(buckets: dict[str, dict[str, dict[str, Any]]]) -> str:
    """overlay 自己的指纹。**算法与 store 的 content_hash 不同**，两者不可交叉比较。

    这里排序后序列化，是为了让"同样的内容"无论插入顺序如何都得到同一个指纹 ——
    回放可复现（S8 验收①）靠的就是它。
    """
    canonical = {
        "schema_version": SNAPSHOT_SCHEMA_VERSION,
        **{
            bucket: sorted(items.values(), key=lambda i: (i["name"], i["id"]))
            for bucket, items in buckets.items()
        },
    }
    blob = json.dumps(canonical, ensure_ascii=False, sort_keys=True)
    return "ov:" + hashlib.sha256(blob.encode("utf-8")).hexdigest()[:56]


def apply_overlay(base: SnapshotBundle, changes: list[Change]) -> SnapshotBundle:
    """合成视图。不修改 `base`（deepcopy），不写库。"""
    buckets = _bucket_items(base)
    seq = 0

    for change in changes:
        if change.op not in OPS:
            log.warning("忽略未知变更类型 {}（{}）", change.op, change.name)
            continue
        bucket = BUCKETS.get(change.entity_type)
        if bucket is None:
            log.warning("忽略未知实体类型 {}（{}）", change.entity_type, change.name)
            continue
        items = buckets[bucket]

        if change.op == "add_entity":
            if change.name in items:
                continue
            seq += 1
            items[change.name] = {
                "id": -seq,  # 负 id：一眼看出是"还没落库的候选"
                "name": change.name,
                "business_name": change.payload.get("business_name"),
                "biz_desc": change.payload.get("biz_desc"),
                "usage_rule": change.payload.get("usage_rule"),
                "table": change.payload.get("table"),
                "column": change.payload.get("column"),
                "meta": change.payload.get("meta") or {},
                "aliases": list(change.payload.get("aliases") or []),
            }
        elif change.op == "add_alias":
            item = items.get(change.name)
            if item is None or not change.alias:
                continue  # 实体不在基线里 → 别名无处可挂，宁可丢弃也不凭空造实体
            if change.alias not in item["aliases"]:
                item["aliases"] = sorted([*item["aliases"], change.alias])
        elif change.op == "update_desc":
            item = items.get(change.name)
            if item is None:
                continue
            for key in ("biz_desc", "business_name", "usage_rule"):
                if key in change.payload:
                    item[key] = change.payload[key]
            if change.payload.get("meta"):
                item["meta"] = {**(item.get("meta") or {}), **change.payload["meta"]}
        elif change.op == "deprecate":
            items.pop(change.name, None)
        elif change.op == "add_metric":
            if change.name in items:
                continue
            seq += 1
            items[change.name] = {
                "id": -seq, "name": change.name, "business_name": change.payload.get("business_name"),
                "biz_desc": change.payload.get("biz_desc"), "usage_rule": None,
                "table": change.payload.get("table"), "column": change.payload.get("column"),
                "meta": change.payload.get("meta") or {}, "aliases": [],
            }

    return SnapshotBundle(
        snapshot_id=base.snapshot_id,
        entity_count=sum(len(v) for v in buckets.values()),
        alias_count=sum(len(i.get("aliases") or []) for v in buckets.values() for i in v.values()),
        content_hash=_fingerprint(buckets),
        terms=list(buckets["terms"].values()),
        values=list(buckets["values"].values()),
        metrics=list(buckets["metrics"].values()),
        relations=list(buckets["relations"].values()),
        aliases={},
    )


def same_content(a: SnapshotBundle, b: SnapshotBundle) -> bool:
    """等价性判据：四个桶逐项相同（忽略 id 与顺序）。"""
    def norm(bundle: SnapshotBundle) -> dict[str, list[tuple]]:
        out: dict[str, list[tuple]] = {}
        for bucket in BUCKETS.values():
            out[bucket] = sorted(
                (
                    i["name"], i.get("business_name"), i.get("biz_desc"),
                    i.get("usage_rule"), i.get("table"), i.get("column"),
                    json.dumps(i.get("meta") or {}, sort_keys=True, ensure_ascii=False),
                    tuple(sorted(i.get("aliases") or [])),
                    i.get("status"), i.get("verified_at"), i.get("valid_to"),
                )
                for i in getattr(bundle, bucket)
            )
        return out

    return norm(a) == norm(b)
