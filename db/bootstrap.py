"""系统表自举：启动时按业务分类检查并补齐知识库表（11 张：词典 5 + 画像 5 + 运行 1）。

要解决的问题：`profile.source.assert_ready()` 的第一条查询就是 `data_source`。
表不存在时它抛 `Table 'bi_lex.data_source' doesn't exist` —— 看起来像代码 bug，
实际是"库/表还没建"。把建表提到自检之前，首次启动就能直接跑通，
剩下的报错才是真故障。

建表方式：按 `db/models` 的 ORM 声明生成 CREATE TABLE 语句并执行
（`Base.metadata.create_all(checkfirst=True)`）。表清单也从模型反推，
所以"模型加了表、自举漏了表"不会发生。

明确的代价：没有版本戳，也就没有增量迁移能力 —— `create_all` 对**已存在**的表只跳过、
不补列。模型给旧表加列时，这里不会替你把列加上，需要手工 `ALTER TABLE`。
换来的是没有迁移目录、没有脚本链，空库首次启动一次到位。

日志口径（方便用日志判断"到底有没有系统表"）：
    系统表检查：库=mysql:127.0.0.1:3306/bi_lex 应有 11 张（词典/画像/运行 三类）
    系统表[词典] 5 张：已存在 0/5，缺失 5 张 → 自动创建
    系统表创建完成：新建 11 张 / 已存在 0 张 / 失败 0 张
    系统表就绪：11/11 张齐全
"""

from __future__ import annotations

import re
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Callable

from sqlalchemy import Engine, create_engine, inspect, text
from sqlalchemy.pool import NullPool

import db  # noqa: F401  触发全部模型注册（registry 里才拿得到全部表）
from config.settings import settings
from db.session import get_system_engine
from telemetry.logger import get_logger

log = get_logger(__name__)


# 业务分类：键与 `db/models/*.py` 的模块名一一对应，新增模型文件不必再改这里。
GROUP_LABELS = OrderedDict(
    [
        ("lex", "词典"),
        ("prof", "画像"),
        ("run", "运行"),
    ]
)

# CREATE DATABASE 的库名不能参数化，只能拼字符串 —— 先用白名单卡死，防配置注入。
_SAFE_DB_NAME = re.compile(r"^[A-Za-z0-9_$]+$")


class SystemTableError(RuntimeError):
    """系统表自举失败。带明确原因抛给启动流程，不做"先跑起来再说"的降级。"""


@dataclass
class GroupState:
    """一个业务分类的检查结果。"""

    label: str
    total: int
    existing: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "total": self.total,
            "existing": list(self.existing),
            "missing": list(self.missing),
        }


@dataclass
class BootstrapReport:
    """自举结果。

    `existing` = 检查时刻已存在的表，`created` = 本次新建，`missing` = 建完仍缺的表；
    三者互斥，`len(existing) + len(created) + len(missing) == total`。
    `groups` 是**检查时刻**的分组快照（哪一类缺了哪几张），用来定位问题。
    """

    database: str
    auto_init: bool
    database_created: bool
    total: int
    existing: list[str]
    created: list[str]
    missing: list[str]
    groups: dict[str, GroupState]

    @property
    def ok(self) -> bool:
        return not self.missing

    def to_dict(self) -> dict:
        return {
            "database": self.database,
            "auto_init": self.auto_init,
            "database_created": self.database_created,
            "total": self.total,
            "existing": list(self.existing),
            "created": list(self.created),
            "missing": list(self.missing),
            "ok": self.ok,
            "groups": {label: state.to_dict() for label, state in self.groups.items()},
        }


# --------------------------------------------------------------------------
# 表清单：从 ORM 声明反推，避免"模型加了表、自举漏了表"
# --------------------------------------------------------------------------
def table_groups() -> "OrderedDict[str, list[str]]":
    """按业务分类归集系统表名。分组依据是模型所在模块，不是手写清单。

    """
    buckets: dict[str, list[str]] = {}
    for mapper in db.Base.registry.mappers:
        cls = mapper.class_
        module = cls.__module__.rsplit(".", 1)[-1]
        label = GROUP_LABELS.get(module, module)
        buckets.setdefault(label, []).append(cls.__tablename__)

    ordered: "OrderedDict[str, list[str]]" = OrderedDict()
    for label in GROUP_LABELS.values():
        if label in buckets:
            ordered[label] = sorted(buckets.pop(label))
    for label in sorted(buckets):  # 将来新增的模型文件：按名字排在已知分类之后
        ordered[label] = sorted(buckets[label])
    return ordered


# --------------------------------------------------------------------------
# 库级前置：系统库不存在时先建空库（否则连库就失败，谈不上建表）
# --------------------------------------------------------------------------
def _ensure_database() -> bool:
    url = settings.system_db_url
    if url.get_backend_name() != "mysql":
        return False  # 非 MySQL 方言不代建库（SQLite 等本地库文件由使用者提供）

    name = url.database or ""
    if not name:
        raise SystemTableError("系统库未配置库名（SYS_MYSQL_DATABASE 为空）")
    if not _SAFE_DB_NAME.match(name):
        raise SystemTableError(f"系统库名不合法：{name!r}（只允许字母/数字/下划线/美元符）")

    # 注意：`url.set(database=None)` 在 SQLAlchemy 2.x 里是**空操作**（库里仍带 bi_lex，
    # 连接直接报 1049），必须用空串把库名摘掉，才能连到 server 级做 information_schema 查询。
    server = create_engine(url.set(database=""), poolclass=NullPool, future=True)
    try:
        with server.connect() as conn:
            hit = conn.execute(
                text(
                    "select schema_name from information_schema.schemata "
                    "where schema_name = :name"
                ),
                {"name": name},
            ).first()
            if hit:
                return False
            conn.exec_driver_sql(
                f"CREATE DATABASE `{name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            )
    except Exception as exc:  # noqa: BLE001
        raise SystemTableError(
            f"系统库 {name} 不存在且创建失败：{type(exc).__name__}: {exc}"
            f"（检查账号是否有 CREATE 权限，或手工建库后重启）"
        ) from exc
    finally:
        server.dispose()

    log.warning("系统库不存在，已创建空库：{}（随后建表）", name)
    return True


# --------------------------------------------------------------------------
# 建表：直接执行模型生成的 CREATE TABLE（已存在的表跳过）
# --------------------------------------------------------------------------
def _create_tables(engine: Engine) -> None:
    """按 ORM 声明建表。`checkfirst=True`：逐表判断，已存在的不动。

    不用 `tables=[...]` 白名单：metadata 里就是这 11 张，传白名单只是把同一份清单
    抄第二遍，将来多一张模型就会悄悄漏建。
    """
    db.Base.metadata.create_all(engine, checkfirst=True)


def _existing_tables(engine: Engine) -> set[str]:
    return set(inspect(engine).get_table_names())


def _identity(engine: Engine) -> str:
    url = engine.url
    backend = url.get_backend_name()
    if backend == "sqlite":
        return f"sqlite:{url.database or ':memory:'}"
    return f"{backend}:{url.host}:{url.port}/{url.database}"


def _log_groups(groups: "OrderedDict[str, GroupState]", auto_init: bool) -> None:
    for label, state in groups.items():
        if not state.missing:
            log.info("系统表[{}] {} 张：已存在 {}/{}（无缺失）", label, state.total, state.total, state.total)
            continue
        tail = "自动创建" if auto_init else "未创建（DB_AUTO_INIT=false）"
        log.info(
            "系统表[{}] {} 张：已存在 {}/{}，缺失 {} 张（{}）→ {}",
            label,
            state.total,
            len(state.existing),
            state.total,
            len(state.missing),
            ", ".join(state.missing),
            tail,
        )


# --------------------------------------------------------------------------
# 主入口
# --------------------------------------------------------------------------
def ensure_system_tables(
    *,
    engine: Engine | None = None,
    create: Callable[[], None] | None = None,
) -> BootstrapReport:
    """检查并补齐系统表，返回结构化结果（日志已按分类打好）。

    参数：
    - `engine`：注入的引擎（测试用）。不传则用 settings 里的系统库。
    - `create`：注入的建表动作（测试用）。不传则按模型执行 CREATE TABLE。

    库不可达 / 无建表权限 / 建完仍缺失 → 抛 `SystemTableError`。
    带病启动的代价是后面每个阶段都要重新查一遍"到底是表没建还是代码错了"。
    """
    groups_plain = table_groups()
    expected = [t for tables in groups_plain.values() for t in tables]

    owned = engine is None
    auto_init = settings.db_auto_init if owned else True

    database_created = False
    if owned:
        if auto_init:
            database_created = _ensure_database()
        engine = get_system_engine()

    identity = _identity(engine)
    try:
        before = _existing_tables(engine)
    except Exception as exc:  # noqa: BLE001
        # 库不存在 / 账号无权限 / 服务没起 —— 都属于"连不上"，报明确原因而不是抛裸 SQLAlchemy 异常
        log.error("无法读取系统库表清单：{}: {}", type(exc).__name__, exc)
        raise SystemTableError(
            f"系统库不可达（{identity}）：{type(exc).__name__}: {exc}"
        ) from exc

    groups: "OrderedDict[str, GroupState]" = OrderedDict()
    for label, tables in groups_plain.items():
        existed = [t for t in tables if t in before]
        groups[label] = GroupState(
            label=label,
            total=len(tables),
            existing=existed,
            missing=[t for t in tables if t not in before],
        )

    missing_before = [t for t in expected if t not in before]

    log.info(
        "系统表检查：库={} 应有 {} 张（{} 类：{}）",
        identity,
        len(expected),
        len(groups),
        "/".join(groups.keys()),
    )
    _log_groups(groups, auto_init)

    if not missing_before:
        log.info("系统表已存在：{}/{} 张齐全，跳过建表", len(expected), len(expected))
        return BootstrapReport(
            database=identity,
            auto_init=auto_init,
            database_created=database_created,
            total=len(expected),
            existing=sorted(before & set(expected)),
            created=[],
            missing=[],
            groups=groups,
        )

    if not auto_init:
        log.warning(
            "系统表缺失 {} 张，但 DB_AUTO_INIT=false，未创建：{}",
            len(missing_before),
            ", ".join(missing_before),
        )
        return BootstrapReport(
            database=identity,
            auto_init=auto_init,
            database_created=database_created,
            total=len(expected),
            existing=sorted(before & set(expected)),
            created=[],
            missing=missing_before,
            groups=groups,
        )

    log.info("系统表缺失 {} 张，开始建表：{}", len(missing_before), ", ".join(missing_before))
    run_create = create or (lambda: _create_tables(engine))
    try:
        run_create()
    except SystemTableError:
        raise
    except Exception as exc:  # noqa: BLE001
        log.error("系统表创建失败：{}: {}", type(exc).__name__, exc)
        raise SystemTableError(
            f"系统表创建失败（{identity}）：{type(exc).__name__}: {exc}"
        ) from exc

    after = _existing_tables(engine)
    created = sorted(t for t in expected if t in after and t not in before)
    remaining = [t for t in expected if t not in after]

    if remaining:
        log.error(
            "系统表创建后仍缺失 {} 张：{}。常见原因：账号无 CREATE 权限、"
            "外键依赖的父表被跳过，或建表语句被库静默丢弃 —— 看上面的创建异常，"
            "或手工执行 db/models 对应模型的 CREATE TABLE",
            len(remaining),
            ", ".join(remaining),
        )
        raise SystemTableError(f"系统表创建后仍缺失 {len(remaining)} 张：{', '.join(remaining)}")

    log.info("系统表创建完成：新建 {} 张（{}）", len(created), ", ".join(created) or "无")
    log.info(
        "系统表就绪：{}/{} 张齐全（本次新建 {}，失败 0）",
        len(expected),
        len(expected),
        len(created),
    )

    return BootstrapReport(
        database=identity,
        auto_init=auto_init,
        database_created=database_created,
        total=len(expected),
        existing=sorted(before & set(expected)),
        created=created,
        missing=[],
        groups=groups,
    )
