"""服务启动入口：一条命令拉起 HTTP 接口。

    python main.py                    # 用 .env 里的 APP_HOST / APP_PORT
    python main.py --port 5060        # 临时换端口
    python main.py --reload           # 开发热重载
    python main.py --check            # 只做启动自检，不拉起服务

设计边界：
- 本文件**只做进程编排**（参数解析 → uvicorn.run），不承载任何业务与取数逻辑。
  HTTP 装配在 `api/main.py`，取数在 `api/services/`，配置在 `config/settings.py`。
- 默认值与仓库唯一配置源保持一致：host/port 读 settings，不在代码里另立一套常量。
"""

from __future__ import annotations

import argparse
import sys
from typing import Sequence

GOAL = "bi-lex 服务入口"

# uvicorn 在 reload 模式下必须拿到 import string —— 传 app 对象会退化成单进程且报警告。
APP_IMPORT_STRING = "api.main:app"


def build_parser() -> argparse.ArgumentParser:
    """命令行参数。默认值延迟到 parse 时从 settings 取，保证 `.env` 改了立刻生效。"""
    from config.settings import settings

    parser = argparse.ArgumentParser(
        prog="main.py",
        description=GOAL,
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--host", default=settings.app_host, help="监听地址")
    parser.add_argument("--port", type=int, default=settings.app_port, help="监听端口")
    parser.add_argument(
        "--reload", action="store_true", help="代码变更自动重载（仅开发用，与 --workers 互斥）"
    )
    parser.add_argument(
        "--workers", type=int, default=1, help="工作进程数（>1 时不能开 --reload）"
    )
    parser.add_argument(
        "--log-level",
        default=settings.log_level.lower(),
        choices=["critical", "error", "warning", "info", "debug", "trace"],
        help="uvicorn 日志级别",
    )
    parser.add_argument(
        "--check", action="store_true", help="只跑启动自检（连库/身份/只读），通过则退出 0"
    )
    return parser


def run(args: argparse.Namespace) -> int:
    if args.reload and args.workers > 1:
        print("[main] --reload 与 --workers > 1 不能同时使用", file=sys.stderr)
        return 2

    if args.check:
        return _preflight()

    import uvicorn

    print(f"[main] http://{args.host}:{args.port}")
    uvicorn.run(
        APP_IMPORT_STRING,
        host=args.host,
        port=args.port,
        reload=args.reload,
        workers=args.workers,
        log_level=args.log_level,
        # reload 只看业务代码，避免 .venv / node_modules / data 变更触发整进程重启。
        reload_includes=["*.py"] if args.reload else None,
    )
    return 0


def _preflight() -> int:
    """复用启动自检：任何一条不满足都不该让服务起来（带病启动后面每个阶段都难查）。"""
    from api.services import health as health_service

    try:
        result = health_service.startup_check()
    except Exception as exc:  # noqa: BLE001
        print(f"[main] 启动自检失败：{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    print(
        "[main] 自检通过 "
        f"身份={result['identity']} 数据库版本={result['server_version']} 只读={result['readonly']}"
    )
    for warning in result.get("warnings") or []:
        print(f"[main] 警告：{warning}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    return run(build_parser().parse_args(argv))


# 兼容 `uvicorn main:app`：让根目录入口与 api.main 暴露同一个 ASGI 应用。
def __getattr__(name: str):
    if name == "app":
        from api.main import app

        return app
    raise AttributeError(name)


if __name__ == "__main__":
    sys.exit(main())
