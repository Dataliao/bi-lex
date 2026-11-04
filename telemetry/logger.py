"""日志：控制台 + 按天滚动文件。全仓只用 `get_logger()`。"""

from __future__ import annotations

import sys
from pathlib import Path

from loguru import logger

from config.settings import settings

_configured = False


def _setup() -> None:
    global _configured
    if _configured:
        return
    logger.remove()
    logger.add(
        sys.stderr,
        level=settings.log_level.upper(),
        format="<green>{time:HH:mm:ss}</green> | <level>{level: <7}</level> | "
               "<cyan>{name}</cyan>:<cyan>{line}</cyan> - <level>{message}</level>",
        enqueue=False,
    )
    log_dir = Path(settings.data_dir) / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    logger.add(
        log_dir / "bi_lex_{time:YYYYMMDD}.log",
        level="DEBUG",
        rotation="00:00",
        retention="14 days",
        encoding="utf-8",
        enqueue=True,
        backtrace=False,
        diagnose=False,
    )
    _configured = True


def get_logger(name: str):
    _setup()
    return logger.bind(module=name)
