"""HTTP 接口层（表现层）。

职责边界（分层守卫在 `tests/test_layering.py` 里强制）：

    main.py     只做**装配**：中间件 + 路由注册 + 生命周期挂载
    lifespan.py 只做**进程生命周期**编排：自检 → 画像 → 调度 → 退出回收
    routers/    只做**协议转换**：HTTP 语义（状态码 / 校验）↔ 领域调用
    services/   只做**取数与用例编排**：唯一允许触碰 db / profile / lexicon / engine 的一层
    schemas.py  只做**契约**：请求/响应模型，不含业务逻辑

依赖方向单向向下：routers 不得直接 import db / engine。需要新能力时在 services 里加一个函数，
而不是在路由里图省事 `from engine... import` —— 那正是分层测试要挡的"写着写着就绕过去"。
"""

from __future__ import annotations

# 服务版本：/healthz 与前端顶栏都读它，改版本只改这一处。
VERSION = "0.6.0-s9"

__all__ = ["VERSION"]
