"""引擎与会话。

两条物理隔离的库（计划 §2.2）：
- 系统库（`bi_lex`）：21 张表，读写。
- 业务库（`business_v2`）：**只读**，由语句白名单 + 只读事务 + 超时三层保护（C8）。

C3 硬约束：业务库 URI 指纹必须与画像来源一致，不一致直接抛错，不降级为告警。
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache
from typing import Any

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from config.settings import ConfigError, settings


class DbIdentityMismatch(ConfigError):
    """画像库 ≠ 执行库。绝不允许带着这个错误继续跑。"""


@lru_cache(maxsize=1)
def get_system_engine() -> Engine:
    return create_engine(
        settings.system_db_url,
        pool_pre_ping=True,
        pool_recycle=1800,
        future=True,
        echo=False,
    )


@lru_cache(maxsize=1)
def get_business_engine() -> Engine:
    return create_engine(
        settings.business_db_url,
        pool_pre_ping=True,
        pool_recycle=1800,
        future=True,
        echo=False,
    )


@lru_cache(maxsize=1)
def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_system_engine(), expire_on_commit=False, future=True)


@contextmanager
def system_session() -> Iterator[Session]:
    """系统库事务边界。调用方负责 commit；异常回滚。"""
    session = get_session_factory()()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


@contextmanager
def readonly_business_conn() -> Iterator[Any]:
    """业务库只读连接。

    读事务由服务端强制（`SET SESSION TRANSACTION READ ONLY`），
    但这只是第 2 层 —— 它挡不住 `SELECT SLEEP(100)` 之类，
    所以第 3 层（语句白名单 + `max_execution_time` 提示）在 engine 层做。
    """
    engine = get_business_engine()
    conn = engine.connect()
    try:
        conn.exec_driver_sql("SET SESSION TRANSACTION READ ONLY")
        yield conn
    finally:
        conn.close()


def assert_business_identity(expected: str) -> None:
    """启动自检 / 画像前置检查。

    expected 形如 `mysql:127.0.0.1:3306/business_v2`。
    """
    actual = settings.db_identity()
    if expected.strip() and expected.strip() != actual:
        raise DbIdentityMismatch(
            f"画像库与执行库不一致：画像={expected} 执行={actual}。"
            "这种组合会生成带错误类型假设的 SQL，而且执行不报错 —— 直接拒跑。"
        )


def ping_both() -> dict[str, str]:
    """/healthz 用：两边各打一次，结果只回状态不回口令。"""
    out: dict[str, str] = {}
    for name, engine in (("system", get_system_engine()), ("business", get_business_engine())):
        try:
            with engine.connect() as conn:
                conn.execute(text("select 1"))
            out[name] = "ok"
        except Exception as exc:  # noqa: BLE001 健康检查要吞异常并如实上报
            out[name] = f"fail: {type(exc).__name__}"
    return out


def dispose_all() -> None:
    for fn in (get_system_engine, get_business_engine):
        if fn.cache_info().currsize:
            fn().dispose()
