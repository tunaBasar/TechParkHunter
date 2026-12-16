"""Arama çalışması uçları: POST /api/search/runs, GET /api/search/runs/latest,
POST /api/search/runs/{id}/collect-stop. (Telefon uçları phone-done/phone-progress 2026-12-16 kaldırıldı.)"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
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


@router.post("/runs/{run_id}/collect-stop")
async def collect_stop(run_id: int):
    """Toplamayı durdurur; değerlendirme bu çalışmada toplanan ilanlarla sürer."""
    try:
        return await runs.collect_stop(run_id)
    except runs.RunNotFound:
        raise HTTPException(404, "Arama bulunamadı") from None
    except runs.RunStateError:
        return JSONResponse(status_code=409, content={"detail": "Bu arama sürmüyor."})
