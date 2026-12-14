"""Arama planı uçları: GET/PUT /api/search-plan, POST /api/search-plan/suggest."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.ai.providers.base import ProviderError, ProviderLimited, ProviderNotConfigured
from app.jobs import search_plan as sp

router = APIRouter()


class PlanBody(BaseModel):
    keywords: Any = None
    places: Any = None
    levels: Any = None
    posted_within_days: Optional[Any] = None


@router.get("")
async def get_plan():
    return sp.get_plan()


@router.put("")
async def put_plan(body: PlanBody):
    try:
        plan = sp.save_plan(body.model_dump(), "user")
    except sp.PlanError as exc:
        raise HTTPException(400, str(exc)) from None
    from app.jobs.location_gate import regate_current_user

    await regate_current_user()  # plan yerleri taşınma/ülke bağlamına girer
    return plan


@router.post("/suggest")
async def suggest_plan():
    try:
        return await sp.suggest()
    except ProviderNotConfigured:
        raise HTTPException(409, "Yapay zeka sağlayıcısı atanmamış; Ayarlar > Yapay zeka'dan "
                                 "değerlendirme görevine bir sağlayıcı ata.") from None
    except sp.NoProfile as exc:
        raise HTTPException(409, str(exc)) from None
    except sp.PlanError as exc:
        raise HTTPException(502, f"Yapay zeka geçerli bir plan önermedi: {exc}") from None
    except ProviderLimited as exc:
        raise HTTPException(409, str(exc)) from None
    except ProviderError as exc:
        raise HTTPException(502, f"Yapay zeka sağlayıcısı hata verdi: {exc}") from None
