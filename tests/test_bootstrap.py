"""系统表自举（db.bootstrap）。

用 SQLite 内存库 + 注入建表动作，不依赖 MySQL —— 这样"缺表才建、全有就跳、部分缺只补缺的"
这三条边界能随时回归。真库上的建表另有启动冒烟覆盖。
"""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.pool import StaticPool

import db  # noqa: F401  注册全部模型
from db.base import Base
from db.bootstrap import SystemTableError, ensure_system_tables, table_groups

EXPECTED_TOTAL = 11


@pytest.fixture()
def engine():
    eng = create_engine(
        "sqlite://",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
        future=True,
    )
    yield eng
    eng.dispose()


def _create_all(engine) -> None:
    # 只建自举契约覆盖的 11 张。
    # 它们不参与自举检查，混进来会让本文件的条数断言变成假数字。
    names = [t for tables in table_groups().values() for t in tables]
    Base.metadata.create_all(engine, tables=[Base.metadata.tables[n] for n in names])


def _boom() -> None:  # 不该被调用时用它暴露问题
    raise AssertionError("系统表齐全时不得执行建表")


def test_groups_cover_all_tables() -> None:
    """分类必须覆盖全部 11 张，且不漏表 —— 靠 ORM 反推而不是手写清单。"""
    groups = table_groups()
    assert list(groups) == ["词典", "画像", "运行"]
    assert sum(len(v) for v in groups.values()) == EXPECTED_TOTAL
    assert len(groups["词典"]) == 5
    assert len(groups["画像"]) == 5
    assert len(groups["运行"]) == 1


def test_creates_all_when_empty(engine) -> None:
    report = ensure_system_tables(engine=engine, create=lambda: _create_all(engine))

    assert report.ok
    assert report.total == EXPECTED_TOTAL
    assert report.existing == []
    assert len(report.created) == EXPECTED_TOTAL
    assert report.missing == []
    assert len(inspect(engine).get_table_names()) == EXPECTED_TOTAL


def test_second_start_is_noop(engine) -> None:
    ensure_system_tables(engine=engine, create=lambda: _create_all(engine))
    again = ensure_system_tables(engine=engine, create=_boom)

    assert again.ok
    assert again.created == []
    assert len(again.existing) == EXPECTED_TOTAL
    assert all(state.missing == [] for state in again.groups.values())


def test_only_missing_tables_are_created(engine) -> None:
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        conn.exec_driver_sql("DROP TABLE lex_entry_evidence")

    report = ensure_system_tables(engine=engine, create=lambda: _create_all(engine))

    assert report.created == ["lex_entry_evidence"]
    assert len(report.existing) == EXPECTED_TOTAL - 1
    # groups 是检查时刻的快照：缺的那张记在 missing 里，正是定位问题要看的信息
    assert report.groups["词典"].missing == ["lex_entry_evidence"]
    assert "lex_entry_evidence" not in report.groups["词典"].existing


def test_failure_raises_with_reason(engine) -> None:
    def _broken() -> None:
        raise RuntimeError("permission denied")

    with pytest.raises(SystemTableError) as excinfo:
        ensure_system_tables(engine=engine, create=_broken)
    assert "permission denied" in str(excinfo.value)


def test_still_missing_after_upgrade_raises(engine) -> None:
    """建表动作"成功"但表没真的建出来（例如静默回滚）—— 必须报错，不能当作已就绪。"""

    def _noop() -> None:
        return None

    with pytest.raises(SystemTableError):
        ensure_system_tables(engine=engine, create=_noop)


def test_report_serializable(engine) -> None:
    report = ensure_system_tables(engine=engine, create=lambda: _create_all(engine))
    payload = report.to_dict()

    assert payload["ok"] is True
    assert payload["database"] == "sqlite::memory:"
    assert set(payload["groups"]) == {"词典", "画像", "运行"}
    assert set(payload["groups"]["词典"]) == {"total", "existing", "missing"}
