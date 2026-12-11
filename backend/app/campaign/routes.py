"""Teknokent kampanyası uç noktaları (docs/api_contract.md, "Teknokent kampanyası")."""

from __future__ import annotations

from typing import Optional
from urllib.parse import urlparse

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.campaign import importer, parks, scan

router = APIRouter()
PREVIEW_LIMIT = 10


@router.get("/parks")
async def list_parks():
    return parks.park_counts()


MAX_SCAN_PARKS = 30


class ScanBody(BaseModel):
    slugs: list[str] = Field(default_factory=list)


def _start_scan(slugs: list[str]):
    slugs = list(dict.fromkeys(s for s in slugs if isinstance(s, str)))
    if not slugs:
        raise HTTPException(400, "En az bir teknokent seç.")
    if len(slugs) > MAX_SCAN_PARKS:
        raise HTTPException(400, f"Tek seferde en çok {MAX_SCAN_PARKS} teknokent taranabilir.")
    plist = []
    for s in slugs:
        park = parks.get_park(s)
        if not park:
            raise HTTPException(404, "Teknokent bulunamadı.")
        plist.append(park)
    try:
        return scan.start(plist)
    except scan.ScanBusy as exc:
        raise HTTPException(409, str(exc)) from None


@router.post("/scan", status_code=202)
async def start_bulk_scan(body: ScanBody):
    return _start_scan(body.slugs)


@router.post("/parks/{slug}/scan", status_code=202)
async def start_scan(slug: str):
    return _start_scan([slug])


@router.get("/jobs/current")
async def current_job():
    return scan.current()


@router.post("/jobs/current/cancel")
async def cancel_job():
    return scan.cancel()


class ParkBody(BaseModel):
    name: str = Field(default="", max_length=120)
    city: str = Field(default="", max_length=80)
    list_url: str = Field(default="", max_length=500)
    detail_pattern: Optional[str] = Field(default=None, max_length=200)
    dry_run: bool = True


def _clean(body: ParkBody) -> tuple[str, str, str, str | None]:
    name = " ".join(body.name.split())
    url = body.list_url.strip()
    u = urlparse(url)
    if u.scheme not in ("http", "https") or not u.netloc:
        raise HTTPException(400, "Liste adresi http(s) ile başlayan tam bir adres olmalı.")
    if not name:
        raise HTTPException(400, "Teknokent adı boş olamaz.")
    pattern = (body.detail_pattern or "").strip() or None
    return name, " ".join(body.city.split()), url, pattern


@router.post("/parks")
async def add_park(body: ParkBody):
    """dry_run: önizleme (ilk 10 firma, kaydetmez). dry_run=false: park tanımını kaydeder."""
    name, city, url, pattern = _clean(body)
    if body.dry_run:
        async def run(reader):
            return await importer.collect(reader, url, pattern, limit=PREVIEW_LIMIT, max_pages=3)

        try:
            used, firms = await importer.with_playwright(run)
        except Exception as exc:
            raise HTTPException(502, f"Liste sayfası okunamadı: {type(exc).__name__}") from None
        return {"found": len(firms), "detail_pattern": used or "",
                "sample": [f.public() for f in firms[:PREVIEW_LIMIT]]}
    from app.platform.tenancy import current_user_id

    try:
        park = parks.save_park(name, city, url, pattern or "", current_user_id())
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None
    row = next((p for p in parks.park_counts() if p["slug"] == park["slug"]), None)
    return JSONResponse(row, status_code=201)


class PrepareBody(BaseModel):
    slugs: list[str] = Field(min_length=1, max_length=100)
    limit: int = Field(default=20, ge=1, le=200)
    use_template: bool = False


@router.post("/prepare")
async def prepare(body: PrepareBody):
    """Sağlayıcı kullanılabilirse yapay zeka işi (yazım + bağımsız inceleme), değilse şablon onayı
    sorulur; use_template=true şablonla hazırlar."""
    from app.campaign import drafting
    from app.campaign.template import TemplateError

    try:
        return await drafting.begin(body.slugs, body.limit, body.use_template)
    except scan.ScanBusy as exc:
        raise HTTPException(409, str(exc)) from None
    except TemplateError as exc:
        raise HTTPException(409, str(exc)) from None
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from None


def init() -> None:
    parks.init_shared()
