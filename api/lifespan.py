"""进程生命周期：启动时把"必须先就绪"的东西按依赖顺序跑一遍，退出时回收连接池。

放在独立模块，是为了让 `api/main.py` 只剩装配 —— 一个文件同时管路由和中途日志，
出问题时最先要读的那段代码就被埋在最底下。
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI

from api.services import bootstrap, lexicon
from api.services import health as health_service
from config.settings import settings
from telemetry.logger import get_logger

log = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):  # noqa: ANN201
    """建表 → 自检 → 冷启动画像 → 词典检查 → 开调度；退出时停调度、收连接。"""
    bootstrap.bootstrap_system_tables()
    ready = health_service.startup_check()
    log.info(
        "bi-lex 启动 env={} db={} 版本={} 只读账号={}",
        settings.app_env, ready["identity"], ready["server_version"], ready["readonly"],
    )
    bootstrap.bootstrap_profile()

    # 词典不自动灌：bootstrap 产出的是 candidate，放行是人的判断（生产走变更集 + 回放 + 签署）。
    if lexicon.lexicon_snapshot_id() is None:
        log.warning(
            "词典为空：检索不到业务术语，生成的 SQL 只能靠 schema 硬猜。"
            "依次执行 tools/cli.py lexicon bootstrap → lexicon promote（开发期放行，会自动重建快照）"
        )

    yield
    bootstrap.shutdown()
    log.info("bi-lex 退出")
