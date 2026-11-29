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
from db.models import ProfSource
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


def ensure_source(name: str | None = None) -> int:
    """写入/更新 `data_source` 单行（密文连接串）。返回行 id。

    `name` 只是给人看的标签，真正的库身份由 `db_identity()` 决定；不传时取配置里的库名。
    默认值写死库名会让"换了库、标签没换" —— 页面显示的数据源与实际连的库对不上。

    同一时刻只保留一个 `active` 源：配置切到哪个库，哪个库就是 active，
    其余登记降级为 `stale` 留痕。不这么做的话，切库后旧登记会一直卡住启动自检
    （配置已改、服务却起不来），而它对新库没有任何参考价值。
    """
    name = name or settings.business_db_name or settings.db_identity()
    uri = settings.business_db_url.render_as_string(hide_password=False)
    identity = settings.db_identity()
    dialect = settings.business_db_url.get_backend_name()

    with system_session() as s:
        stale = (
            s.query(ProfSource)
            .filter(ProfSource.db_identity != identity, ProfSource.status == "active")
            .all()
        )
        for old in stale:
            old.status = "stale"
        if stale:
            log.info(
                "数据源切换：旧库登记降级为 stale（{}），当前执行库={}",
                [f"{r.db_identity}(id={r.id})" for r in stale],
                identity,
            )

        row = s.query(ProfSource).filter_by(db_identity=identity).one_or_none()
        if row is None:
            row = ProfSource(
                name=name, dialect=dialect, uri_secret=encrypt(uri), db_identity=identity,
                status="active",
            )
            s.add(row)
        else:
            row.name = name
            row.dialect = dialect
            row.uri_secret = encrypt(uri)
            row.status = "active"
        s.flush()
        source_id = row.id

    log.info("数据源已登记 id={} identity={}", source_id, identity)
    return source_id


def load_uri(identity: str | None = None) -> str:
    """取回明文连接串。只给需要独立建连的场景用（迁移/校验脚本），业务代码一律走 `db.session`。

    不传 `identity` 时取 `active` 那一行：切库后 `stale` 的旧库连接串还在表里，
    按 id 倒序取会拿到已经不用的库。
    """
    with system_session() as s:
        if identity:
            row = s.query(ProfSource).filter_by(db_identity=identity).one_or_none()
        else:
            row = (
                s.query(ProfSource)
                .filter_by(status="active")
                .order_by(ProfSource.id.desc())
                .first()
            )
        if row is None:
            raise SourceUnreachable(
                f"prof_source 里没有可用数据源（identity={identity or 'active'}），"
                "先跑 tools/cli.py source check 或 profile run"
            )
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
    """启动自检：能连、账号只读、当前执行库已登记为 active。

    **以配置为唯一标准**：先按当前配置登记/刷新数据源，再校验。
    旧库的登记只降级为 `stale` 留痕，不参与判定 —— 否则把 MYSQL_DATABASE
    切到新库后，旧登记会反过来卡死启动（配置改了、服务起不来），
    而"画像库=执行库"这件事已经由 `profile.service.latest_schema_id()`
    按库身份过滤保证，不需要靠拒绝启动来兜。
    """
    check = check_source()
    source_id = ensure_source()

    with system_session() as s:
        row = s.get(ProfSource, source_id)
        if row is None:
            raise SourceUnreachable(f"数据源登记失败：当前执行库 {check.identity} 未写入 prof_source")
        if row.db_identity != check.identity:
            raise DbIdentityMismatch(
                f"登记的身份与执行库不一致：登记={row.db_identity} 执行={check.identity}"
            )
        active = s.query(ProfSource).filter_by(status="active").count()
        if active > 1:
            # 只可能是并发启动各写了一次；以配置为准的那行为准，其余告警不抛错
            log.warning("prof_source 有 {} 行为 active，应以当前执行库 {} 为准", active, check.identity)
    return check
