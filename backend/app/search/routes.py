"""Arama çalışması uçları: POST /api/search/runs, GET /api/search/runs/latest,
POST /api/search/runs/{id}/phone-done, POST /api/search/runs/{id}/phone-progress."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from typing import Literal

from pydantic import BaseModel, Field

from app.search import runs

router = APIRouter()


@router.post("/runs")
async def start_run(body: dict | None = None):
    try:
        return runs.start("manual")
    except runs.RunActive as exc:
        return JSONResponse(status_code=409, content={"detail": "Bir arama zaten sürüyor.", "run": exc.run})


@router.get("/runs/latest")
async def latest_run():
    """Son çalışma; hiç çalışma yoksa null. `evaluating`: bu kullanıcı için süren toplu
    değerlendirme var mı (Durdur düğmesi için)."""
    from app.ai.evaluate import evaluating

    r = runs.latest()
    return {**r, "evaluating": evaluating()} if r else None


class PhoneDone(BaseModel):
    found: int = Field(default=0, ge=0, le=10000)


@router.post("/runs/{run_id}/phone-done")
async def phone_done(run_id: int, body: PhoneDone):
    try:
        # DB yazması iş parçacığında: olay döngüsü kilitlenmez (aiosqlite işlemi sürerken)
        return await asyncio.to_thread(runs.phone_done, run_id, body.found)
    except runs.RunNotFound:
        raise HTTPException(404, "Arama bulunamadı") from None
    except runs.RunStateError:
        # Geç gelen bildirim (arama bitti/atlandı/iptal ya da zaten bildirildi): hata değil.
        return {"ok": True, "late": True}


class PhoneProgress(BaseModel):
    site: Literal["linkedin", "indeed"]
    done: int = Field(ge=0, le=1000)
    total: int = Field(ge=0, le=1000)


@router.post("/runs/{run_id}/phone-progress")
async def phone_progress(run_id: int, body: PhoneProgress):
    """Telefonun site başına ilerlemesi; telefon zamanlayıcısını tazeler. Bitmiş çalışmaya
    gelirse 200 {ok, late: true}."""
    try:
        return await asyncio.to_thread(runs.phone_progress, run_id, body.site, body.done, body.total)
    except runs.RunNotFound:
        raise HTTPException(404, "Arama bulunamadı") from None


@router.post("/runs/{run_id}/collect-stop")
async def collect_stop(run_id: int):
    """Toplamayı durdurur; değerlendirme bu çalışmada toplanan ilanlarla sürer."""
    try:
        return await runs.collect_stop(run_id)
    except runs.RunNotFound:
        raise HTTPException(404, "Arama bulunamadı") from None
    except runs.RunStateError:
        return JSONResponse(status_code=409, content={"detail": "Bu arama sürmüyor."})
