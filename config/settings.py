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
    # 加密 data_source.uri_secret 的密钥。未配置时退化为进程内随机密钥（重启后旧密文不可解，
    # 会明确报错而不是解出乱码），因此正式环境必须显式配置。
    secret_key: SecretStr = SecretStr("")
    data_dir: Path = PROJECT_ROOT / "data"

    # ---------- 业务库（执行侧） ----------
    db_uri: str = ""
    mysql_host: str = "127.0.0.1"
    mysql_port: int = 3306
    mysql_user: str = "root"
    mysql_password: SecretStr = SecretStr("")
    mysql_database: str = "business_v2"

    # ---------- 系统库（21 张表所在，独立于业务库） ----------
    sys_db_uri: str = ""
    sys_mysql_database: str = "bi_lex"
    # 启动时若缺系统表则自动建表（走 alembic，含审计只读触发器）。库不存在时先建空库。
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
    llm_transport: str = "auto"  # auto | openai_compat | native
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
    top_k_vector: int = 8
    top_k_daac: int = 20
    score_threshold: float = 0.35

    # ---------- SQL 防护 ----------
    max_rows: int = 500
    statement_timeout_ms: int = 5000
    max_sql_length: int = 8000
    max_repair_attempts: int = 2

    # ---------- Schema 注入 ----------
    schema_prune_min_chars: int = 6000  # 0=总是裁剪  -1=从不裁剪

    # ---- 时效与巡检（S9）----
    freshness_warn_days: int = 90      # 超过 → 降权第一档
    freshness_stale_days: int = 180    # 超过 → 标记 stale（仍留在召回池，权重更低）
    freshness_decay_warn: float = 0.85
    freshness_decay_stale: float = 0.6
    patrol_enabled: bool = False       # 默认关：开发/测试不该被定时任务打扰
    patrol_hour: int = 3
    patrol_min_hits: int = 5           # 命中次数少于它不评估"改写率"（样本太小）
    patrol_rewrite_rate: float = 0.3   # 命中后仍失败的占比超它 → 进复核队列
    schema_include_comment: bool = False
    # 逗号分隔的「表.字段」名单。**保持字符串类型**：pydantic-settings 会先按 JSON
    # 解析复杂类型再交给校验器，写成 list[str] 会让 .env 里的逗号串直接报错。
    schema_comment_whitelist: str = ""

    # ---------- 演化 ----------
    replay_subset_max: int = 40
    snapshot_full_recheck_every: int = 10

    @field_validator("llm_temperature")
    @classmethod
    def _temp_range(cls, v: float) -> float:
        if not 0.0 <= v <= 2.0:
            raise ValueError("llm_temperature 必须在 [0, 2]")
        return v

    @property
    def comment_whitelist(self) -> list[str]:
        return [x.strip() for x in self.schema_comment_whitelist.split(",") if x.strip()]

    # ---------- 派生 ----------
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
            database=self.mysql_database,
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
