"""Toplu başvuru uçları (/api/apply/...). apply_routes.include ile bağlanır."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.apply import batches as bt

router = APIRouter()


def _err(exc: bt.BatchError) -> JSONResponse:
    return JSONResponse({"detail": exc.detail}, status_code=exc.status)


class BatchBody(BaseModel):
    job_ids: list[str] = Field(min_length=1, max_length=bt.MAX_SUGGESTED)


class ItemBody(BaseModel):
    state: str = Field(min_length=1, max_length=20)
    reason: Optional[str] = Field(default=None, max_length=200)


@router.get("/apply/batch/suggested")
async def batch_suggested():
    return await bt.suggested()


@router.post("/apply/batches")
async def batch_create(body: BatchBody):
    try:
        return await bt.create_batch(body.job_ids)
    except bt.BatchError as exc:
        return _err(exc)


@router.get("/apply/batches/current")
async def batch_current():
    bt.init()
    bt.resume_if_possible()
    return bt.current()  # parti hiç yoksa null


@router.post("/apply/batches/{batch_id}/items/{job_id}")
async def batch_item(batch_id: str, job_id: str, body: ItemBody):
    try:
        return bt.set_item_state(batch_id, job_id, body.state, body.reason)
    except bt.BatchError as exc:
        return _err(exc)


@router.post("/apply/batches/{batch_id}/cancel")
async def batch_cancel(batch_id: str):
    try:
        return bt.cancel(batch_id)
    except bt.BatchError as exc:
        return _err(exc)
