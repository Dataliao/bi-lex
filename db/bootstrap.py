"""系统表自举：启动时按业务分类检查并补齐知识库表（21 张）。

要解决的问题：`profile.source.assert_ready()` 的第一条查询就是 `data_source`。
表不存在时它抛 `Table 'bi_lex.data_source' doesn't exist` —— 看起来像代码 bug，
实际是"库/表还没建"。把建表提到自检之前，首次启动就能直接跑通，
剩下的报错才是真故障。

为什么走 alembic 而不是 `Base.metadata.create_all()`：
`lex_audit` 的只读约束是**触发器**（迁移 a7c1f2b90d34）。`create_all` 只建表、不建触发器，
两者都会让 `CREATE TABLE` 成功，但 `create_all` 建出来的库能 UPDATE/DELETE 审计表 ——
这是静默失效，比报错难查得多（S9 验收③）。

日志口径（方便用日志判断"到底有没有系统表"）：
    系统表检查：库=mysql:127.0.0.1:3306/bi_lex 应有 21 张（词典/画像/运行 三类）
    系统表[词典] 8 张：已存在 0/8，缺失 8 张 → 自动创建
    系统表创建完成：新建 21 张 / 已存在 0 张 / 失败 0 张
    系统表就绪：21/21 张齐全
"""

from __future__ import annotations

import re
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Callable

from sqlalchemy import Engine, create_engine, inspect, text
from sqlalchemy.pool import NullPool

import db  # noqa: F401  触发全部模型注册（registry 里才拿得到 21 张表）
from config.settings import PROJECT_ROOT, settings
from db.session import get_system_engine
from telemetry.logger import get_logger

log = get_logger(__name__)

MIGRATIONS_DIR = PROJECT_ROOT / "db" / "migrations"

# 业务分类：键与 `db/models/*.py` 的模块名一一对应，新增模型文件不必再改这里。
GROUP_LABELS = OrderedDict(
    [
        ("lexicon", "词典"),
        ("profile", "画像"),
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
    """按业务分类归集系统表名。分组依据是模型所在模块，不是手写清单。"""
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
# 建表：走 alembic，表 + 触发器 + 版本戳一次到位
# --------------------------------------------------------------------------
def _alembic_upgrade() -> None:
    from alembic import command
    from alembic.config import Config

    if not MIGRATIONS_DIR.exists():
        raise SystemTableError(f"找不到迁移目录：{MIGRATIONS_DIR}")

    # 故意不加载 alembic.ini：env.py 会对它跑 fileConfig(disable_existing_loggers=True)，
    # 那会把 uvicorn 的 logger 一起关掉 —— 服务起来后访问日志全没了，很难发现是建表引起的。
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    command.upgrade(cfg, "head")


def _existing_tables(engine: Engine) -> set[str]:
    return set(inspect(engine).get_table_names())


def _revision_gap(engine: Engine) -> tuple[str, str] | None:
    """系统库的 alembic 版本是否落后于代码。返回 `(当前, head)`；齐平或读不到返回 None。

    只查不升：表齐但版本落后意味着**缺列/缺触发器**（例如本次迁移新增的 query_trace.channel），
    这种库"看着能跑"，报错要等到某条 SQL 才炸。升级动作留给用户，日志里把命令写清楚。
    """
    try:
        from alembic.config import Config
        from alembic.script import ScriptDirectory

        cfg = Config()
        cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
        head = ScriptDirectory.from_config(cfg).get_current_head()
        with engine.connect() as conn:
            row = conn.execute(text("select version_num from alembic_version")).first()
        current = str(row[0]) if row else ""
        if current and head and current != head:
            return current, str(head)
    except Exception:  # noqa: BLE001  版本表缺失/多 head 分支等都不该挡住启动
        return None
    return None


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
    upgrade: Callable[[], None] | None = None,
) -> BootstrapReport:
    """检查并补齐系统表，返回结构化结果（日志已按分类打好）。

    参数：
    - `engine`：注入的引擎（测试用）。不传则用 settings 里的系统库。
    - `upgrade`：注入的建表动作（测试用）。不传则跑 alembic upgrade head。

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
        if owned:
            gap = _revision_gap(engine)
            if gap:
                log.warning(
                    "系统表版本落后：alembic {} → head {}。表齐但可能缺列/缺触发器，"
                    "执行 `alembic upgrade head` 后再启动",
                    gap[0],
                    gap[1],
                )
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
    run_upgrade = upgrade or _alembic_upgrade
    try:
        run_upgrade()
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
            "系统表创建后仍缺失 {} 张：{}。"
            "常见原因：表被手工删过但 alembic_version 仍停在 head，"
            "upgrade 认为无事可做 —— 手工重建这几张表，或 alembic downgrade -1 后重新 upgrade",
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
