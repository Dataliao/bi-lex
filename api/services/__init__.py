"""取数与应用服务层：路由层唯一允许调用的地方。

按**用例领域**分包，而不是按技术分层（没有 `repository.py` 这种万能文件）：

    health.py     服务自检与健康探针（/healthz、启动自检）
    bootstrap.py  进程启动/退出时的自举编排（建表、画像、调度、连接回收）
    lexicon.py    词典状态与构建（页面「构建词典」按钮的取数侧）
    query.py      问答（主链路入口）
    trace.py      问答留痕（列表 / 单条详情）
    mining.py     挖掘与审核（投喂 → 待审 → 审核 → 上线）

每个模块共同遵守两条纪律：

1. **重依赖延迟导入**（函数体内 import engine/lexicon）：路由层启动不该因为
   某个下游包初始化失败而整体起不来，也让循环导入不可能发生。
2. **异常翻译成本层语义**（如 `BusyError` / `BadRequestError`）：HTTP 状态码由
   routers 决定，services 只说"业务上发生了什么"。
"""

from __future__ import annotations
