"""给挖掘用的结构摘要：只放**这条 SQL 涉及的表**，而且带上取值分布。

为什么不能省掉取值：模型看到 `orders.status` 只能猜"状态"，
看到 `1 → 待付款，2 → 已付款 …` 才能写出"统计营收要排除已退款（4）"这种可用的口径。
这一步的取舍和生成侧相反 —— 生成侧怕结构块太胖（占 71% 字符），
挖掘侧是**一次性、离线**的，宁可多给两千字也要把值给全。

为什么只挑涉及的表：整库塞进去，模型会把不相关的表也编进结论里
（"这个指标要 JOIN 商品表"，而那条 SQL 里根本没有商品表）。
"""

from __future__ import annotations

from typing import Any

import sqlglot
from sqlglot import exp

from db.models import ProfEnum
from db.session import system_session
from profile.service import get_schema
from telemetry.logger import get_logger

log = get_logger(__name__)

# 最多给多少枚举值/列 —— 超了说明这张表的列本身不适合做取值摘要
MAX_ENUM_VALUES = 12
MAX_COLUMNS_PER_TABLE = 40


def tables_of(sql: str) -> list[str]:
    """从 SQL 里取真实涉及的表名（去掉库名前缀，保序去重）。

    用 sqlglot 而不是正则：`select * from orders o join order_items i ...` 里的别名
    与子查询用正则会一并抓进来，最后变成"表 orders 的列 o.xxx"这种不存在的知识。
    """
    seen: list[str] = []
    try:
        statements = sqlglot.parse(sql, read="mysql")
    except Exception as exc:  # noqa: BLE001  解析失败不该让整次挖掘挂掉
        log.warning("挖掘：SQL 解析失败，改为不做表过滤：{}", type(exc).__name__)
        return []
    for stmt in statements:
        if stmt is None:
            continue
        for table in stmt.find_all(exp.Table):
            name = (table.name or "").lower()
            if name and name not in seen:
                seen.append(name)
    return seen


def _enum_values(tables: list[str]) -> dict[tuple[str, str], list[str]]:
    """取这几张表的枚举取值（值 + 中文标签 + 频次）。

    值消歧的唯一来源是 `prof_enum`，这里不直连业务库 —— 与在线检索同一条规矩：
    挖掘也不该在业务库上跑 `select distinct`。
    """
    if not tables:
        return {}
    out: dict[tuple[str, str], list[tuple[str, str | None, int | None]]] = {}
    with system_session() as s:
        rows = (
            s.query(
                ProfEnum.table_name, ProfEnum.column_name, ProfEnum.value,
                ProfEnum.label, ProfEnum.freq, ProfEnum.snapshot_id,
            )
            .filter(ProfEnum.table_name.in_(tables))
            .order_by(ProfEnum.snapshot_id.desc(), ProfEnum.freq.desc())
            .all()
        )
    latest: dict[tuple[str, str], int] = {}
    for table, column, value, label, freq, snap in rows:
        key = (table, column)
        # 只认最新一份画像快照，避免同名列两个版本的值混在一起
        latest.setdefault(key, snap)
        if snap != latest[key]:
            continue
        bucket = out.setdefault(key, [])
        if len(bucket) >= MAX_ENUM_VALUES:
            continue
        text = f"{value}" + (f"（{label}）" if label else "") + (f" ×{freq}" if freq else "")
        bucket.append(text)
    return {k: v for k, v in out.items()}  # type: ignore[misc]


def digest(sql: str) -> tuple[str, list[str]]:
    """返回 (结构摘要文本, 涉及表名)。表名给校验器用来卡"字段是否真实存在"。"""
    tables = tables_of(sql)
    schema: dict[str, Any] = get_schema()
    enums = _enum_values(tables)

    wanted = [t for t in schema.get("tables", []) if not tables or t.get("name", "").lower() in tables]
    if not wanted:
        # SQL 里引用了画像里没有的表 —— 交给校验器去挡，这里给空摘要
        return "", tables

    lines: list[str] = []
    for t in wanted:
        name = t.get("name", "")
        comment = t.get("comment") or ""
        lines.append(f"表 {name}" + (f"（{comment}）" if comment else ""))
        pk = t.get("primary_key")
        if pk:
            lines.append(f"  主键：{pk}")
        for col in (t.get("columns") or [])[:MAX_COLUMNS_PER_TABLE]:
            parts = [f"  {col.get('name')} {col.get('type')}"]
            if col.get("comment"):
                parts.append(f"—— {col['comment']}")
            meta = []
            if col.get("semantic_type"):
                meta.append(f"语义 {col['semantic_type']}")
            if col.get("distinct") is not None:
                meta.append(f"基数 {col['distinct']}")
            if meta:
                parts.append("（" + "，".join(meta) + "）")
            lines.append("".join(parts))
            values = enums.get((name, col.get("name", "")), [])
            if values:
                lines.append("    取值：" + "；".join(values))
        lines.append("")
    return "\n".join(lines), tables
