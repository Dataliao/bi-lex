"""挖掘与审核路由：投喂 → 待审 → 逐条审核 → 上线 / 作废。

状态码语义（前端据此决定提示文案，不必解析业务错误码）：
    200 成功
    400 审核动作不被允许（状态不符 / 下标越界 / 一条都没采纳 / SQL 未过只读校验）
    404 批次不存在
    409 批次已签或已作废（重复点击）—— 与 400 分开，前端才能把"手快点了两下"和
        "这条确实不该签"区分开
    502 挖掘模型不通 —— 与"挖出 0 条"是两件事，不能混（C9）
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from api.schemas import MineRequest, ReviewDecideRequest, ReviewNoteRequest
from api.services import mining as mining_service

router = APIRouter(tags=["mining"])


def _http(exc: Exception, status: int) -> HTTPException:
    return HTTPException(status_code=status, detail=str(exc))


def _review_http(exc: Exception) -> HTTPException:
    """审核类异常 → 400 / 409。

    409 专门给"只有 draft 能XXX"：那是重复点击的典型形态，前端据此提示
    "这条已经处理过了"，而不是当成参数错误。按消息文本判断有点糙，
    但这条文案本身就是服务层的契约（见 lexicon/changeset.py 的规矩 1）。
    """
    text = str(exc)
    if "只有 draft 能" in text:
        return _http(exc, 409)
    return _http(exc, 400)


@router.post("/api/mine")
def api_mine(payload: MineRequest) -> dict[str, Any]:
    """跑一次挖掘（真实调模型）。产出进 draft 变更集，**不上线**。"""
    try:
        return mining_service.mine_and_persist(
            payload.question, payload.sql, operator=payload.operator
        )
    except mining_service.MiningFailed as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except mining_service.ReviewError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/api/review/pending")
def api_review_pending(limit: int = Query(default=50, ge=1, le=200)) -> list[dict[str, Any]]:
    """待审批次（`origin='mined'` 且仍是 draft）。"""
    return mining_service.pending(limit)


@router.get("/api/review/item/{changeset_id}")
def api_review_detail(changeset_id: int) -> dict[str, Any]:
    """批次详情：原始问题 + SQL + 逐条改动（含改前值）。"""
    try:
        return mining_service.detail(changeset_id)
    except mining_service.ChangesetMissing as exc:
        raise _http(exc, 404) from exc


@router.post("/api/review/item/{changeset_id}/decide")
def api_review_decide(changeset_id: int, payload: ReviewDecideRequest) -> dict[str, Any]:
    """逐条采纳 / 驳回。只记录结论，不上线。"""
    try:
        return mining_service.decide(
            changeset_id,
            accepted=payload.accepted,
            rejected=payload.rejected,
            note=payload.note,
        )
    except mining_service.ChangesetMissing as exc:
        raise _http(exc, 404) from exc
    except mining_service.ReviewError as exc:
        raise _review_http(exc) from exc


@router.post("/api/review/item/{changeset_id}/approve")
def api_review_approve(
    changeset_id: int, payload: ReviewNoteRequest | None = None
) -> dict[str, Any]:
    """审核通过 → 写条目、重建发布、切当前指针。知识在这一刻真正上线。"""
    body = payload or ReviewNoteRequest()
    try:
        return mining_service.approve(changeset_id, operator=body.operator, note=body.note)
    except mining_service.ChangesetMissing as exc:
        raise _http(exc, 404) from exc
    except mining_service.ReviewError as exc:
        raise _review_http(exc) from exc


@router.post("/api/review/item/{changeset_id}/discard")
def api_review_discard(
    changeset_id: int, payload: ReviewNoteRequest | None = None
) -> dict[str, Any]:
    """整批作废（保留记录）。驳回的批次本身就是"模型会怎么想错"的语料。"""
    body = payload or ReviewNoteRequest()
    try:
        return mining_service.discard(changeset_id, operator=body.operator, note=body.note)
    except mining_service.ChangesetMissing as exc:
        raise _http(exc, 404) from exc
    except mining_service.ReviewError as exc:
        raise _review_http(exc) from exc
