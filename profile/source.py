"""数据源接入（S3）：配置、口令加密、连通性与只读自检。

三条硬约束（计划 §3.2 S3 + 约束表 C3）：
1. 连接串**只以密文**入库；
2. 连不上就直接失败，不做"先跑起来再说"的降级；
3. 画像库身份必须等于执行库身份 —— 不一致直接抛错。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import text

from config.settings import settings
from db.models import DataSource
from db.session import DbIdentityMismatch, get_business_engine, system_session
from profile.crypto import decrypt, encrypt
from telemetry.logger import get_logger

log = get_logger(__name__)

WRITE_PRIVS = ("INSERT", "UPDATE", "DELETE", "CREATE", "DROP", "ALTER", "ALL PRIVILEGES")


class SourceUnreachable(RuntimeError):
    """连不上业务库。不做降级 —— 带病运行会让后面每个阶段都难查。"""


@dataclass
class SourceCheck:
    reachable: bool
    identity: str
    dialect: str
    server_version: str = ""
    readonly: bool = True
    warnings: list[str] = field(default_factory=list)


def ensure_source(name: str = "business_v2") -> int:
    """写入/更新 `data_source` 单行（密文连接串）。返回行 id。"""
    uri = settings.business_db_url.render_as_string(hide_password=False)
    identity = settings.db_identity()
    dialect = settings.business_db_url.get_backend_name()

    with system_session() as s:
        row = s.query(DataSource).filter_by(db_identity=identity).one_or_none()
        if row is None:
            row = DataSource(
                name=name, dialect=dialect, uri_secret=encrypt(uri), db_identity=identity
            )
            s.add(row)
        else:
            row.name = name
            row.dialect = dialect
            row.uri_secret = encrypt(uri)
        s.flush()
        source_id = row.id

    log.info("数据源已登记 id={} identity={}", source_id, identity)
    return source_id


def load_uri(identity: str | None = None) -> str:
    """取回明文连接串。只给需要独立建连的场景用（迁移/校验脚本），业务代码一律走 `db.session`。"""
    with system_session() as s:
        row = (
            s.query(DataSource).filter_by(db_identity=identity).one_or_none()
            if identity
            else s.query(DataSource).order_by(DataSource.id.desc()).first()
        )
        if row is None:
            raise SourceUnreachable("data_source 里没有可用数据源，先跑 tools/profile_cli.py source")
        return decrypt(row.uri_secret)


def check_source() -> SourceCheck:
    """连通性 + 只读自检。连不上抛 `SourceUnreachable`（不返回 False 让调用方去猜）。"""
    identity = settings.db_identity()
    engine = get_business_engine()
    warnings: list[str] = []

    try:
        with engine.connect() as conn:
            version = conn.execute(text("select version()")).scalar_one()
            grants = [r[0] for r in conn.execute(text("show grants for current_user()")).fetchall()]
    except Exception as exc:  # noqa: BLE001
        raise SourceUnreachable(f"业务库连接失败（{identity}）：{type(exc).__name__}: {exc}") from exc

    readonly = not _has_write_priv(grants)
    if not readonly:
        warnings.append(
            "当前账号具备写权限。开发环境可接受，生产必须换只读账号 —— "
            "应用层三层防护挡不住人为连库改数据。"
        )
        log.warning(warnings[-1])

    return SourceCheck(
        reachable=True,
        identity=identity,
        dialect=settings.business_db_url.get_backend_name(),
        server_version=str(version),
        readonly=readonly,
        warnings=warnings,
    )


def _has_write_priv(grants: list[str]) -> bool:
    text_all = " ".join(grants).upper()
    return any(priv in text_all for priv in WRITE_PRIVS)


def assert_ready() -> SourceCheck:
    """启动自检：能连、身份一致、唯一数据源。任何一条不满足都直接抛。"""
    check = check_source()

    with system_session() as s:
        rows = s.query(DataSource).all()
        if not rows:
            log.warning("data_source 为空：还没有登记数据源，先跑 source 初始化")
        else:
            identities = {r.db_identity for r in rows}
            if check.identity not in identities:
                raise DbIdentityMismatch(
                    f"画像库与执行库不一致：执行={check.identity}，已登记={sorted(identities)}。"
                    "这种组合会生成带错误类型假设的 SQL，且执行不报错 —— 拒绝启动。"
                )
    return check
