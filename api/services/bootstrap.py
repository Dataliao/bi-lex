"""启动/退出编排：把"进程起来之前必须就绪的东西"按依赖顺序排好。

顺序不是随意的（错一次就要查半天）：

    建表 → 启动自检 → 冷启动画像 → 词典检查 → 开调度

- 建表必须在自检之前：自检第一条就查 `data_source`，缺表时报的是"Table doesn't exist"，
  看起来像代码 bug，实际是库还没建。
- 画像必须在自检之后：画像要连业务库扫元数据，得先确认业务库可达、身份一致。
- 词典**不自动灌**：bootstrap 产出的是 candidate，放行是人的判断（生产走变更集 + 回放 + 签署）。

放在服务层而不是 `main.py`，是因为入口不许直接碰 db / profile / engine（分层守卫）。
"""

from __future__ import annotations


from telemetry.logger import get_logger

log = get_logger(__name__)


def bootstrap_system_tables() -> dict:
    """缺表即建（按模型执行 CREATE TABLE）。幂等，重复启动不重复建。"""
    from db.bootstrap import ensure_system_tables

    result = ensure_system_tables()
    log.info(
        "系统表自举结果：库={} 已存在={}/{} 本次新建={} 仍缺失={}",
        result.database,
        len(result.existing),
        result.total,
        len(result.created),
        len(result.missing),
    )
    return result.to_dict()


def bootstrap_profile() -> dict:
    """冷启动画像：一张快照都没有时采集一次，否则跳过。"""
    from profile.coldstart import ensure_profile

    result = ensure_profile()
    log.info(
        "冷启动画像结果：源={} 跳过={} snapshot={} 表={} 列={}",
        result.source,
        result.skipped,
        result.snapshot_id,
        result.tables,
        result.columns,
    )
    return result.to_dict()


def shutdown() -> None:
    """连接池回收。放在这里而不是路由层，是为了让 api/main.py 完全不碰 db。"""
    from db.session import dispose_all

    dispose_all()
