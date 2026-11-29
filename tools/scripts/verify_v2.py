"""结构自检（零 token）：9 张表、单行 current、内容自洽、发布与画像同批。

跑法：`python tools/cli.py verify`
退出码 0 = 全部通过；1 = 有问题（逐条打印）。
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from sqlalchemy import text  # noqa: E402

from db.models import ALL_TABLES  # noqa: E402
from db.session import get_system_engine, system_session  # noqa: E402
from lexicon.store import current_snapshot_id, load_snapshot, profile_alignment_warning  # noqa: E402

EXPECTED_TABLES = {model.__tablename__ for model in ALL_TABLES}


def main() -> int:
    problems: list[str] = []

    with get_system_engine().connect() as c:
        rows = {
            r[0]
            for r in c.execute(
                text(
                    "select table_name from information_schema.tables "
                    "where table_schema = database()"
                )
            )
        }
    missing = EXPECTED_TABLES - rows
    extra = rows - EXPECTED_TABLES - {"alembic_version"}
    if missing:
        problems.append(f"缺表：{sorted(missing)}")
    if extra:
        problems.append(f"多出非预期表：{sorted(extra)}")

    with system_session() as s:
        current = s.execute(
            text("select count(*) from lex_release where is_current = 1")
        ).scalar()
        total_release = s.execute(text("select count(*) from lex_release")).scalar()
    if current and current != 1:
        problems.append(f"is_current = 1 的行数应为 1，实际 {current}")

    bundle = load_snapshot()
    if bundle is None:
        print("· 还没有发布快照（首次使用需先跑 lexicon 构建），其余检查跳过")
    else:
        entries = len(bundle.terms) + len(bundle.values) + len(bundle.metrics)
        if entries + len(bundle.relations) != bundle.entity_count:
            problems.append(
                f"entity_count {bundle.entity_count} ≠ 内容条数 {entries + len(bundle.relations)}"
            )
        alias_total = sum(len(v) for v in bundle.aliases.values())
        if alias_total != bundle.alias_count:
            problems.append(f"alias_count {bundle.alias_count} ≠ 别名条数 {alias_total}")
        print(
            f"· 发布 #{bundle.snapshot_id}：条目 {entries}（term {len(bundle.terms)} / "
            f"value {len(bundle.values)} / metric {len(bundle.metrics)}）"
            f" 关系 {len(bundle.relations)} 别名 {bundle.alias_count}"
            f" hash {bundle.content_hash[:12]}"
        )
        warn = profile_alignment_warning()
        if warn:
            problems.append(warn)

    print(f"· 表 {len(rows)} 张 · 发布 {total_release} 份 · 当前 {current_snapshot_id()}")
    if problems:
        print("\n✗ 校验未通过：")
        for p in problems:
            print("  -", p)
        return 1
    print("\n✓ 结构自检通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
