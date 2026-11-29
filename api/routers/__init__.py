"""路由层：一个文件一个资源域，只做协议转换。

    health.py   /healthz
    query.py    /api/query                       —— 主链路
    lexicon.py  /api/lexicon/*                   —— 词典状态与构建
    trace.py    /api/traces                      —— 问答留痕
    mining.py   /api/mine、/api/review/*          —— 挖掘 → 待审 → 审核 → 上线

回放与评测两组路由仍然下线（对应表没有恢复）：挖掘的入口是人给的"问题 + 正确 SQL"，
不依赖题库。

新增路由的规矩：**在这里建文件、在 `ROUTERS` 里登记一行**，不要在 `api/main.py` 里堆 `@app.get`。
"""

from __future__ import annotations

from fastapi import FastAPI

from api.routers import health, lexicon, mining, query, trace

ROUTERS = (
    health.router,
    query.router,
    lexicon.router,
    trace.router,
    mining.router,
)


def register(app: FastAPI) -> None:
    for router in ROUTERS:
        app.include_router(router)


__all__ = ["ROUTERS", "register"]
