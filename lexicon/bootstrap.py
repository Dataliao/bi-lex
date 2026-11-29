"""词典冷启动：把画像事实转成条目（S2 一次，S4 换成 LLM 产出）。

为什么不直接让模型生成词典：冷启动阶段先把"事实"灌进去，能立刻验证链路是否贯通；
生成质量的优化放到 S4，那时才需要对照 34 题看它到底有没有用（C2：规则层不能靠数据层替代）。

本模块只做**可核验的事实搬运**，不做推断：
- 列注释 → `biz_desc`（事实型）。注释里那句"仅统计已付款订单"这类口径话术**不进** `usage_rule`，
  宁可先空着 —— 旧系统就是在这里净 −5 的（C1）。
"""

from __future__ import annotations

import re

from typing import Any

from sqlalchemy import select

from db.models import RETRIEVABLE, Entry, ProfColumn, ProfEnum, ProfSnapshot, ProfRelation
from db.session import system_session
from db.models import Evidence
from lexicon.state import IllegalTransition
from lexicon.store import (
    SnapshotBundle,
    add_alias,
    add_evidence,
    build_snapshot,
    transition,
    upsert_entity,
)
from telemetry.logger import get_logger

log = get_logger(__name__)


def bootstrap_from_profile(snapshot_id: int) -> SnapshotBundle:
    """把某个画像快照灌成词典条目，然后生成词典快照。幂等：重复跑不会产生重复条目。"""
    with system_session() as s:
        schema = s.get(ProfSnapshot, snapshot_id)
        if schema is None:
            raise ValueError(f"画像快照不存在：{snapshot_id}")

        columns = s.query(ProfColumn).filter_by(snapshot_id=snapshot_id).all()
        enums = s.query(ProfEnum).filter_by(snapshot_id=snapshot_id).all()
        relations = s.query(ProfRelation).filter_by(snapshot_id=snapshot_id).all()

        created = updated = 0
        for col in columns:
            comment = _clean_comment(_column_comment(schema.content, col.table_name, col.column_name))
            definition, usage_hint = split_definition(comment)
            short_name = _short_business_name(definition)
            entity, is_new = upsert_entity(
                s,
                entity_type="term",
                name=f"{col.table_name}.{col.column_name}",
                table_name=col.table_name,
                column_name=col.column_name,
                business_name=short_name,
                biz_desc=definition,
                meta={"usage_hint": usage_hint} if usage_hint else None,
                source="profile",
                confidence=1.0,
            )
            created += int(is_new)
            updated += int(not is_new)

            add_alias(s, entity.id, col.column_name, alias_type="term")
            if short_name:
                # 短注释本身就是业务叫法，必须进别名表，否则中文问题检索不到它
                add_alias(s, entity.id, short_name, alias_type="term")
            if is_new or _evidence_changed(s, entity.id, _fact_claim(col)):
                add_evidence(
                    s, entity.id,
                    kind="schema_fact",
                    claim=_fact_claim(col),
                    support={
                        "null_rate": float(col.null_rate) if col.null_rate is not None else None,
                        "distinct": col.distinct_count,
                        "samples": col.samples or [],
                        "semantic_type": col.semantic_type,
                    },
                    source={"type": "profile", "snapshot_id": snapshot_id,
                            "table": col.table_name, "column": col.column_name},
                    confidence=_confidence(col),
                )

        # 表级条目：过去冷启动只搬列，`orders`/`brands`/`categories` 这些表本身不算条目，
        # 于是"品牌""分类"这类只提到表的问法一条都命中不了 —— 表没命中，关联边也拉不进来。
        # 表注释是画像里现成的事实（`商品分类表（两级，自关联）`），搬过来就能算条目，
        # 完全符合"只做可核验的事实搬运"这条约束。
        for tbl in schema.content.get("tables") or []:
            tname = tbl.get("name")
            if not tname:
                continue
            comment = _clean_comment(tbl.get("comment"))
            business = _table_business_name(comment)
            entity, is_new = upsert_entity(
                s,
                entity_type="term",
                name=tname,
                table_name=tname,
                column_name=None,
                business_name=business,
                biz_desc=comment,
                source="profile",
                confidence=1.0,
            )
            created += int(is_new)
            updated += int(not is_new)
            add_alias(s, entity.id, tname, alias_type="term")
            if business:
                add_alias(s, entity.id, business, alias_type="term")

        label_cache: dict[tuple[str, str], dict[str, str]] = {}
        for enum in enums:
            key = (enum.table_name, enum.column_name)
            if key not in label_cache:
                label_cache[key] = _enum_labels(_column_comment(schema.content, *key))
            # 数字码的中文标签只能从列注释里挖：`层级：1=一级分类，2=二级分类`。
            # 没有它，Prompt 里就只剩 `categories.level = '1'，出现 10 次` —— 模型无从知道 1 是"一级"。
            label = enum.label or label_cache[key].get(str(enum.value)) or ""
            entity, is_new = upsert_entity(
                s,
                entity_type="value",
                name=f"{enum.table_name}.{enum.column_name}={enum.value}",
                table_name=enum.table_name,
                column_name=enum.column_name,
                biz_desc=label,
                meta={"value": enum.value, "freq": enum.freq,
                      "ratio": float(enum.ratio) if enum.ratio is not None else None},
                source="profile",
                confidence=1.0,
            )
            created += int(is_new)
            updated += int(not is_new)
            # 别名不只在新建时加：存量实体也要能补上"一级分类"这类叫法，否则老库永远缺
            add_alias(s, entity.id, enum.value, alias_type="value")
            if label:
                add_alias(s, entity.id, label, alias_type="value")
            if is_new:
                add_evidence(
                    s, entity.id,
                    kind="enum_fact",
                    claim=f"{enum.table_name}.{enum.column_name} 的取值 {enum.value} 出现 {enum.freq} 次",
                    support={"freq": enum.freq,
                             "ratio": float(enum.ratio) if enum.ratio is not None else None},
                    source={"type": "profile", "snapshot_id": snapshot_id},
                )

        # 关系不进词典表：它归画像域（prof_relation）且由 `build_snapshot` 物化进发布内容。
        # 旧库把 relation 当第四类条目存，与 relation_candidate 形成两份副本 —— 精简时删掉了。
        _ = relations

        retired = _retire_foreign_entries(s, schema.content)

    log.info("冷启动：新建 {} 条 / 命中 {} 条 / 退役异库条目 {} 条", created, updated, retired)
    return build_snapshot(created_by="bootstrap", note=f"from profile snapshot {snapshot_id}")


def _retire_foreign_entries(session: Any, content: dict[str, Any]) -> int:
    """把「不属于当前业务库」的存量条目置为 deprecated，返回退役条数。

    词典表按 (type, name, scope) 唯一，而 scope 目前统一 `shared` —— 换库之后，
    旧库的表名/列名条目仍然在 RETRIEVABLE 里，照样会被物化进发布快照。
    后果不是报错，是召回命中一张新库根本不存在的表，于是写出整条都错、却"看起来正常"的 SQL。

    判定只看表名在不在当前 schema：表名是跨库最不可能巧合相同的东西，
    比按 source 字段或时间戳猜要可靠。
    """
    tables = {t.get("name") for t in (content.get("tables") or []) if t.get("name")}
    if not tables:
        # schema 为空时不动手：宁可留旧条目，也不能因为一次采集失败把词典清空
        log.warning("当前画像没有表，跳过异库条目退役（避免误清空词典）")
        return 0

    pending = session.execute(
        select(Entry).where(
            Entry.status.in_(tuple(RETRIEVABLE)),
            Entry.table_name.is_not(None),
        )
    ).scalars().all()

    retired = 0
    for entry in pending:
        if entry.table_name in tables:
            continue
        try:
            transition(
                session, entry, "deprecated",
                operator="bootstrap", reason=f"表 {entry.table_name} 不在当前业务库",
            )
            retired += 1
        except IllegalTransition as exc:  # 状态机不允许时如实报出，不静默跳过
            log.warning("条目 {} 无法退役：{}", entry.name, exc)
    if retired:
        log.info("退役 {} 条不属于当前业务库的词典条目（表不在当前 schema）", retired)
    return retired


def _column_comment(content: dict[str, Any], table: str, column: str) -> str:
    for t in content.get("tables", []):
        if t.get("name") != table:
            continue
        for c in t.get("columns", []):
            if c.get("name") == column:
                return c.get("comment") or ""
    return ""


# "1=一级分类" / "1青铜" 两种写法都认；只取"数字 + 中文/字母"这一种模式，避免误伤普通句子
_ENUM_PAIR = re.compile(r"(\d+)\s*[=＝:：]?\s*([\u4e00-\u9fff][\u4e00-\u9fffA-Za-z]{0,5})")


def _enum_labels(comment: str) -> dict[str, str]:
    """从列注释里挖「数字码 → 中文标签」。

    这是本系统对"多表示歧义"最便宜的一处修复：库注释 127/127 都写了答案
    （`层级：1=一级分类，2=二级分类`），但过去只把整句塞进 biz_desc，
    取值条目自身是空的 —— 于是 Prompt 里只剩 `level = '1'，出现 10 次`。
    """
    if not comment:
        return {}
    text = comment.split("（")[0]  # 括号里通常是补充说明，不参与映射
    out: dict[str, str] = {}
    for match in _ENUM_PAIR.finditer(text):
        code, label = match.group(1), match.group(2).strip()
        label = re.sub(r"^(表示|为|是)", "", label).strip()  # "0 表示未支付" → "未支付"
        if label and code not in out:
            out[code] = label
    return out

# 口径话术的起点标记：句子里一旦出现这些词，后半句通常是"什么时候该过滤"
USAGE_MARKERS = ("仅统计", "只统计", "不含", "不包括", "不包含", "仅包含", "仅计", "口径")


def split_definition(comment: str | None) -> tuple[str | None, str | None]:
    """把一句注释拆成「定义」与「口径候选」。

    ⚠️ 这是约束表 C1 的落地：`customers.total_amount` 的注释后半句
    「仅统计已付款/已发货/已完成订单」一旦整句进 Prompt，模型会给**整条查询**加
    `order_status` 过滤，旧系统实测净 −5 题。
    因此定义进 `biz_desc`（会渲染），口径进 `meta["usage_hint"]`（**不渲染**，留给 S5 分类器与人工审核）。
    """
    if not comment:
        return None, None
    text = comment.strip()
    for sep in ("；", ";"):
        head, _, tail = text.partition(sep)
        if tail and any(marker in tail for marker in USAGE_MARKERS):
            return head.strip() or None, tail.strip() or None
    for marker in USAGE_MARKERS:
        idx = text.find(marker)
        if idx > 0:
            return text[:idx].strip(" ，,、") or None, text[idx:].strip()
    return text or None, None


def _short_business_name(definition: str | None) -> str | None:
    """取定义的**首个片段**作业务名："订单状态：待付款/…" → "订单状态"。

    只取第一段，不带枚举列表 —— 业务名要能被用户口径说出来，列表不能。
    """
    if not definition:
        return None
    head = definition
    for ch in "：:（(，,、/；;=":
        if ch in head:
            head = head.split(ch, 1)[0]
    head = head.strip()
    if not (2 <= len(head) <= 12):
        return None
    if head.isdigit():
        return None
    return head


def _table_business_name(comment: str | None) -> str | None:
    """表注释 → 业务叫法："商品分类表（两级，自关联）" → "商品分类"。

    只去掉类型后缀和括号补充，不做任何改写 —— 括号里那句"两级，自关联"是说明，
    不是名字（硬塞进名字会把"商品分类两级自关联"变成检索词，谁都命中不了）。
    """
    if not comment:
        return None
    head = comment.split("（", 1)[0].split("(", 1)[0].strip()
    for suffix in ("主表", "明细表", "表"):
        if head.endswith(suffix) and len(head) > len(suffix):
            head = head[: -len(suffix)]
            break
    head = head.strip()
    if not (2 <= len(head) <= 12):
        return None
    return head


def _clean_comment(comment: str) -> str | None:
    text = (comment or "").strip()
    return text or None


def _fact_claim(col: ProfColumn) -> str:
    """事实型断言。**每个数字都必须能在 support 里找到**（S4 验收①的扫描对象）。"""
    bits = [f"{col.table_name}.{col.column_name} 类型 {col.data_type}"]
    if col.semantic_type:
        bits.append(f"语义类型 {col.semantic_type}")
    if col.null_rate is not None:
        bits.append(f"空值率 {float(col.null_rate):.2%}")
    if col.distinct_count is not None:
        bits.append(f"去重值 {col.distinct_count} 个")
    return "，".join(bits)


def _evidence_changed(session, entity_id: int, claim: str) -> bool:
    """同一 kind 的最近一条断言语义相同就不重复写 —— 重跑不该把版本历史灌满。"""
    latest = (
        session.query(Evidence)
        .filter_by(entry_id=entity_id, kind="schema_fact")
        .order_by(Evidence.seq.desc())
        .first()
    )
    return latest is None or latest.claim != claim


def _confidence(col: ProfColumn) -> float:
    """画像阶段算好的置信度（乘积式），存在 naming 里，这里只取出来。"""
    features = col.naming or {}
    value = features.get("confidence")
    return float(value) if isinstance(value, (int, float)) else 1.0
