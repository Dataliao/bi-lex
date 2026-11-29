"""全局配置：唯一真源。

原则（《设计约束表》C3）：
- 模型名、端点、超时、阈值 **全部走配置**，代码里不出现任何具体模型名。
- 画像库与执行库必须是同一个库；一致性由 `db_identity()` 提供指纹，由启动自检强制比对。
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ---------- 运行时 ----------
    app_env: str = "development"
    log_level: str = "INFO"
    # HTTP 服务监听地址。放配置而不是写死在 main.py：容器/局域网演示要改的只是环境变量。
    app_host: str = "127.0.0.1"
    app_port: int = 5055
    # 前后端分离部署时允许的来源，逗号分隔；置空 = 不启用 CORS（同源托管/仅本机代理）。
    # 保持字符串类型：pydantic-settings 会先按 JSON 解析复杂类型再交给校验器。
    app_cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    # 加密 data_source.uri_secret 的密钥。未配置时退化为进程内随机密钥（重启后旧密文不可解，
    # 会明确报错而不是解出乱码），因此正式环境必须显式配置。
    secret_key: SecretStr = SecretStr("")
    data_dir: Path = PROJECT_ROOT / "data"

    # ---------- 业务库（执行侧） ----------
    # 库名**不设默认值**：代码里写死一个库名，换库那天就变成"配置改了、代码还在连旧库"
    # 的静默错位 —— 生成与执行用的不是同一套表，报错还长得像正常结果。
    # 库名的唯一出口是 `business_db_name`，缺失时明确抛 ConfigError。
    db_uri: str = ""
    mysql_host: str = "127.0.0.1"
    mysql_port: int = 3306
    mysql_user: str = "root"
    mysql_password: SecretStr = SecretStr("")
    mysql_database: str = ""

    # 口径规则文件。留空 = `data/rules/<业务库名>.json`（跟着库走，换库换文件）。
    rules_file: str = ""

    # ---------- 系统库（21 张表所在，独立于业务库） ----------
    sys_db_uri: str = ""
    sys_mysql_database: str = "bi_lex"
    # 启动时若缺系统表则自动建表（按模型执行 CREATE TABLE）。库不存在时先建空库。
    # 设 false 降级为"只检查、不建表"：建表属于 DDL，生产环境常由发布流程统一执行。
    db_auto_init: bool = True

    # ---------- 画像 ----------
    # 冷启动画像：系统库里一张快照都没有时，启动阶段自动采集一次（表刚建好必备）。
    # 已有快照不会重采 —— 结构变更由人主动跑 tools/cli.py profile run。
    profile_auto_init: bool = True

    # ---------- 大模型（OpenAI 兼容客户端） ----------
    llm_api_key: SecretStr = SecretStr("")
    llm_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    llm_model: str = ""  # 必填于调用时；不在代码里给默认模型名
    llm_timeout_s: float = 180.0
    llm_max_retries: int = 3
    llm_temperature: float = 0.0
    llm_max_tokens: int = 2048
    # 思考预算。None=不传（模型默认，实测会无限思考）；0=关闭思考；>0=最多想这么多 token。
    # 🔴 实测 `max_tokens` **管不住**思考 token（max_tokens=32 时 completion 仍 896、其中思考 862），
    #    一道三表题能想到 6000+ token、527 秒、两次 180s 超时。要控必须用这个参数。
    llm_thinking_budget: int | None = None

    # ---------- 向量 ----------
    embedding_model: str = ""
    embedding_dimension: int = 1024
    vector_dir: Path = PROJECT_ROOT / "data" / "vector"

    # ---------- SQL 防护 ----------
    max_rows: int = 500
    statement_timeout_ms: int = 5000
    max_sql_length: int = 8000
    max_repair_attempts: int = 2

    # ---------- Schema 注入 ----------
    schema_prune_min_chars: int = 6000  # 0=总是裁剪  -1=从不裁剪

    @field_validator("llm_temperature")
    @classmethod
    def _temp_range(cls, v: float) -> float:
        if not 0.0 <= v <= 2.0:
            raise ValueError("llm_temperature 必须在 [0, 2]")
        return v

    @property
    def cors_origins(self) -> list[str]:
        """CORS 白名单。空串=不启用（同源部署时不需要，也避免放开成 `*`）。"""
        return [x.strip() for x in self.app_cors_origins.split(",") if x.strip()]

    # ---------- 派生 ----------
    @property
    def business_db_name(self) -> str:
        """当前业务库名：执行、画像、口径文件、日志全部从这里取，别处不再各自解析。

        `DB_URI` 优先（带方言/参数时用它），否则取 `MYSQL_DATABASE`。两者都没有就抛 ——
        "连到 server 但没选库"会让后续每条 SQL 都报 `No database selected`，
        那个报错离真正的原因隔了三层。
        """
        if self.db_uri:
            return _from_uri(self.db_uri).database or ""
        name = self.mysql_database.strip()
        if not name:
            raise ConfigError(
                "未配置业务库名：在 .env 设置 MYSQL_DATABASE（或用 DB_URI 给完整连接串）"
            )
        return name

    @property
    def business_db_url(self) -> URL:
        if self.db_uri:
            return _from_uri(self.db_uri)
        return URL.create(
            "mysql+pymysql",
            username=self.mysql_user,
            password=self.mysql_password.get_secret_value(),
            host=self.mysql_host,
            port=self.mysql_port,
            database=self.business_db_name,
            query={"charset": "utf8mb4"},
        )

    @property
    def system_db_url(self) -> URL:
        if self.sys_db_uri:
            return _from_uri(self.sys_db_uri)
        return URL.create(
            "mysql+pymysql",
            username=self.mysql_user,
            password=self.mysql_password.get_secret_value(),
            host=self.mysql_host,
            port=self.mysql_port,
            database=self.sys_mysql_database,
            query={"charset": "utf8mb4"},
        )

    def db_identity(self) -> str:
        """业务库身份指纹：方言:主机:端口/库名。**不含口令**，可安全写进日志与 trace。"""
        url = self.business_db_url
        return f"{url.get_backend_name()}:{url.host}:{url.port}/{url.database}"

    def sys_db_identity(self) -> str:
        url = self.system_db_url
        return f"{url.get_backend_name()}:{url.host}:{url.port}/{url.database}"

    def require_llm(self) -> tuple[str, str]:
        """取 LLM 凭证；缺失时抛可捕获异常而非崩溃（计划 S1 验收②）。"""
        key = self.llm_api_key.get_secret_value()
        if not key:
            raise ConfigError("未配置 llm_api_key，无法调用大模型")
        if not self.llm_model:
            raise ConfigError("未配置 llm_model（不提供默认模型名，必须显式设置）")
        return key, self.llm_model


class ConfigError(RuntimeError):
    """配置缺失。可捕获，不得让进程直接崩。"""


def _from_uri(uri: str) -> URL:
    return URL.create(
        uri.split("://", 1)[0],
        **_parse_uri_body(uri.split("://", 1)[1]),
    )


def _parse_uri_body(body: str) -> dict:
    """最小 URI 解析：user:pass@host:port/db?query。避免依赖 sqlalchemy 私有 API。"""
    from urllib.parse import parse_qs, unquote

    creds, _, rest = body.rpartition("@")
    query: dict = {}
    if "?" in rest:
        rest, _, qs = rest.partition("?")
        query = {k: v[0] for k, v in parse_qs(qs).items()}
    hostport, _, database = rest.partition("/")
    host, _, port = hostport.partition(":")
    out: dict = {}
    if creds:
        user, _, pwd = creds.partition(":")
        out["username"] = unquote(user)
        out["password"] = unquote(pwd)
    if host:
        out["host"] = host
    if port:
        out["port"] = int(port)
    if database:
        out["database"] = database
    if query:
        out["query"] = query
    return out


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
