"""apply uç noktaları. main.py'ye `apply_routes.include(app)` ile bağlanır."""

from __future__ import annotations

import logging
from typing import Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.apply import applicant as applicant_mod
from app.apply import packets as pk

log = logging.getLogger(__name__)
router = APIRouter()


def include(app) -> None:
    app.include_router(router, prefix="/api", tags=["apply"])
    from app.apply.fill_routes import router as fill_router

    app.include_router(fill_router, prefix="/api", tags=["fill"])


def init() -> None:
    from app.live.logmask import install

    install()  # uvicorn erişim günlüğünde ?token=*** maskesi
    pk.init()
    applicant_mod.register_portability()


async def shutdown() -> None:
    return None


# --- Başvuran bilgileri ---------------------------------------------------------

@router.get("/applicant")
async def get_applicant():
    return {"values": applicant_mod.get_applicant(), "fields": applicant_mod.schema()}


@router.put("/applicant")
async def put_applicant(body: dict):
    values = body.get("values", body)
    if not isinstance(values, dict):
        raise HTTPException(422, "Geçersiz gövde.")
    try:
        saved = applicant_mod.set_applicant(values)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    from app.jobs.location_gate import regate_current_user

    await regate_current_user()  # ülke/izin/taşınma değişti: konum şartı kararları yenilenir
    return {"values": saved, "fields": applicant_mod.schema()}


# --- Paketler -------------------------------------------------------------------

class PacketCreate(BaseModel):
    force: bool = False


@router.post("/jobs/{job_id}/packet")
async def create_packet(job_id: str, body: Optional[PacketCreate] = None):
    try:
        return await pk.start_packet(job_id, force=bool(body and body.force))
    except LookupError as exc:
        raise HTTPException(404, str(exc))
    except pk.AlreadyApplied as exc:
        raise HTTPException(409, str(exc))


@router.post("/jobs/{job_id}/packet/cover-letter")
async def packet_cover_letter(job_id: str):
    """Yalnız ön yazı (toplu başvuruda zorunlu ön yazı alanı). Bitince paketi döner."""
    import asyncio

    from app.ai.providers.base import ProviderNotConfigured

    try:  # ProviderLimited: genel işleyici (main.py) 409 döner
        return await pk.cover_letter_for_job(job_id)
    except ProviderNotConfigured as exc:
        raise HTTPException(409, f"Yapay zeka sağlayıcısı atanmamış: {exc}")
    except pk.NoPacket as exc:
        raise HTTPException(409, str(exc))
    except LookupError as exc:
        raise HTTPException(404, str(exc))
    except asyncio.CancelledError:
        raise HTTPException(409, "Durduruldu.")


@router.get("/jobs/{job_id}/packet")
async def job_packet(job_id: str):
    p = pk.get_packet_for_job(job_id)
    if p is None:
        raise HTTPException(404, "Bu ilan için paket yok.")
    return p


def _packet_or_404(packet_id: str) -> dict:
    p = pk.get_packet(packet_id)
    if p is None:
        raise HTTPException(404, "Paket bulunamadı.")
    return p


@router.get("/packets/{packet_id}")
async def get_packet(packet_id: str):
    return _packet_or_404(packet_id)


class PacketPatch(BaseModel):
    cover_letter: Optional[str] = None
    answers: Optional[list[dict]] = None


@router.patch("/packets/{packet_id}")
async def patch_packet(packet_id: str, body: PacketPatch):
    _packet_or_404(packet_id)
    return pk.patch_packet(packet_id, body.cover_letter, body.answers)


@router.get("/packets/{packet_id}/cv.pdf")
async def packet_cv(packet_id: str):
    from pathlib import Path

    p = _packet_or_404(packet_id)
    path = Path(p.get("cv_path") or "")
    if not p.get("cv_path") or not path.exists():
        raise HTTPException(404, "CV henüz hazır değil ya da silinmiş.")
    return FileResponse(path, media_type="application/pdf", filename=f"CV_{packet_id}.pdf")


@router.post("/packets/{packet_id}/applied")
async def packet_applied(packet_id: str):
    _packet_or_404(packet_id)
    return await pk.mark_applied(packet_id, via="manual")
