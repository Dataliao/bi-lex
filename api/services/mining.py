"""挖掘与审核的服务层：挖掘 → 待审 → 审核 → 上线。

这一层的价值是把**三类失败**翻译成路由能处理的东西：
- 模型调不通 → `MiningFailed`（502）。**不能**当成"挖出 0 条"（C9：没生成 ≠ 答错）；
- 批次状态不对 / 下标越界 / 一条没采纳 → `ReviewError`（400）；
- 批次不存在 → `ChangesetMissing`（404）。

分层测试守着一条规矩：**路由层只许 import api/services**。所以 `lexicon.changeset`
的三种异常必须在这里翻完 —— 曾经让路由直接 import 词典层，分层测试当场拦下。

SQL 用 `engine.guard.check()` 过一遍只读判据再喂给模型：挖掘本身不执行 SQL，
但把 `DROP TABLE` 当"知识出处"存进库，会让审核员误以为那条口径有依据。
"""

from __future__ import annotations

from typing import Any

from telemetry.logger import get_logger

log = get_logger(__name__)


class MiningFailed(RuntimeError):
    """挖掘模型调用/解析失败 —— 路由层映射成 502。"""


class ReviewError(RuntimeError):
    """审核动作不被允许 —— 路由层映射成 400。"""


class ChangesetMissing(LookupError):
    """批次不存在 —— 路由层映射成 404。"""


def _translate(fn, *args: Any, **kwargs: Any):
    """把词典层的异常翻译成本层语义。路由层不 import lexicon —— 分层测试守这条。"""
    from lexicon import changeset as cs

    try:
        return fn(*args, **kwargs)
    except cs.ChangesetNotFound as exc:
        raise ChangesetMissing(str(exc)) from exc
    except cs.ChangesetError as exc:
        raise ReviewError(str(exc)) from exc

def _guard_sql(sql: str) -> None:
    """挖 SQL 之前先过只读判据。抛 `ReviewError`（用户输入的问题，属于 400）。"""
    from engine import guard
    from profile.service import get_schema

    schema = get_schema()
    allowed = guard.allowed_tables(schema)
    checked = guard.check(sql, allowed)
    if not checked.ok:
        raise ReviewError(f"这条 SQL 没有通过只读校验：{checked.error}")


def mine_and_persist(
    question: str, sql: str, *, operator: str = "web", client: Any = None
) -> dict[str, Any]:
    """跑一次挖掘并落成待审批次。

    产出为空也是正常结果：返回 `changeset_id` + `change_count=0`，
    让页面能说"这条 SQL 里没挖出新东西"，而不是报错。

    `client` 只给测试注入假模型用；生产走默认客户端。
    """
    from engine.mining import MiningError, mine, persist_changeset

    _guard_sql(sql)
    try:
        outcome = mine(question, sql, client=client)
    except MiningError as exc:
        raise MiningFailed(str(exc)) from exc

    result = persist_changeset(question, sql, outcome, operator=operator)
    result["dropped"] = outcome.dropped
    result["model"] = outcome.model
    return result


def pending(limit: int = 50) -> list[dict[str, Any]]:
    from lexicon import changeset

    return _translate(changeset.pending, limit)


def detail(changeset_id: int) -> dict[str, Any]:
    from lexicon import changeset

    return _translate(changeset.detail, changeset_id)


def decide(
    changeset_id: int,
    *,
    accepted: list[int] | None = None,
    rejected: list[int] | None = None,
    operator: str = "web",
    note: str | None = None,
) -> dict[str, Any]:
    from lexicon import changeset

    return _translate(
        changeset.decide,
        changeset_id,
        accepted=accepted,
        rejected=rejected,
        operator=operator,
        note=note,
    )


def approve(changeset_id: int, *, operator: str = "web", note: str | None = None) -> dict[str, Any]:
    """审核通过 → 写条目 + 重建发布。知识在这一刻真正上线。"""
    from lexicon import changeset

    return _translate(changeset.approve, changeset_id, operator=operator, note=note)


def discard(changeset_id: int, *, operator: str = "web", note: str | None = None) -> dict[str, Any]:
    from lexicon import changeset

    return _translate(changeset.discard, changeset_id, operator=operator, note=note)


__all__ = [
    "MiningFailed",
    "ReviewError",
    "ChangesetMissing",
    "mine_and_persist",
    "pending",
    "detail",
    "decide",
    "approve",
    "discard",
]
