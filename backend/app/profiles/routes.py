"""Site profili uçları: /api/profiles/... Yapay zeka çağrısı yalnız POST prepare'de, site başına tek."""

from __future__ import annotations

import asyncio
from typing import Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.ai.providers.base import ProviderError, ProviderLimited, ProviderNotConfigured
from app.profiles import prepare as prep, store

router = APIRouter()


class PrepareIn(BaseModel):
    lang: Optional[str] = None


def _site(site: str) -> str:
    if site not in prep.SITES:
        raise HTTPException(404, f"Bilinmeyen site: {site}. Geçerli: {', '.join(prep.SITES)}.")
    return site


def _with_cv(pack: dict) -> dict:
    return {**pack, "cv": prep.cv_info()}


@router.get("/cv.pdf")
async def main_cv():
    path = prep.cv_path()
    if not path.is_file():
        raise HTTPException(404, "Önce CV oluştur.")
    return FileResponse(path, media_type="application/pdf", filename=path.name)


@router.post("/{site}/prepare")
async def prepare_site(site: str, body: Optional[PrepareIn] = None):
    _site(site)
    try:
        pack = await prep.prepare(site, (body.lang if body else None))
    except (ProviderNotConfigured, ProviderLimited) as exc:
        raise HTTPException(409, str(exc)) from None
    except ProviderError as exc:
        raise HTTPException(502, f"Yapay zeka sağlayıcısı hata verdi: {exc}") from None
    await asyncio.to_thread(store.save, pack)
    return _with_cv(pack)


@router.get("/{site}")
async def get_site(site: str):
    _site(site)
    pack = await asyncio.to_thread(store.get, site)
    if not pack:
        raise HTTPException(404, "Bu site için hazırlanmış profil yok.")
    return _with_cv(pack)


@router.delete("/{site}")
async def delete_site(site: str):
    _site(site)
    if not await asyncio.to_thread(store.delete, site):
        raise HTTPException(404, "Bu site için hazırlanmış profil yok.")
    return {"ok": True}
