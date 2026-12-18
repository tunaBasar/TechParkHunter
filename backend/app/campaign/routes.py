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


# ---- firma siteleri: doğrulama, onay, elle giriş ----

@router.get("/companies")
async def list_companies(slugs: str = "", filter: str = "unverified"):
    """filter: unverified (doğrulanmamış site ya da e-posta uyarısı), warnings (yalnız e-posta uyarısı), all."""
    from app.campaign import companies

    if filter not in ("unverified", "warnings", "all"):
        raise HTTPException(400, "Geçersiz süzgeç.")
    wanted = [s for s in slugs.split(",") if s.strip()] if slugs else None
    names = {p["slug"]: p["name"] for p in parks.all_parks()}
    rows = parks.user_companies(wanted)
    unverified = [c for c in rows if companies.is_unverified(c)]
    warned = [c for c in rows if (c.get("email_warning") or "").strip()]
    if filter == "unverified":
        ids = {c["id"] for c in unverified} | {c["id"] for c in warned}
        sel = [c for c in rows if c["id"] in ids]
    elif filter == "warnings":
        sel = warned
    else:
        sel = rows
    return {"companies": [companies.public(c, names) for c in sel],
            "counts": {"unverified": len(unverified), "email_warning": len(warned)}}


def _company_or_404(company_id: str) -> dict:
    from app.campaign import companies

    c = companies.get(company_id)
    if c is None:
        raise HTTPException(404, "Firma bulunamadı.")
    return c


@router.post("/companies/{company_id}/confirm-site")
async def confirm_site(company_id: str):
    """Kullanıcı mevcut siteyi onaylar: kaynak user, doğrulanmış."""
    from app.campaign import companies

    c = _company_or_404(company_id)
    if not (c.get("website") or "").strip():
        raise HTTPException(400, "Firmanın kayıtlı bir sitesi yok; siteyi elle gir.")
    companies.mark_trusted(c["id"], "user")
    companies.refresh_email_warning(c)
    return companies.public(companies.get(company_id), {p["slug"]: p["name"] for p in parks.all_parks()})


class SiteBody(BaseModel):
    website: str = Field(default="", max_length=300)
    contact_email: str = Field(default="", max_length=200)


@router.put("/companies/{company_id}/site")
async def set_site(company_id: str, body: SiteBody):
    """Kullanıcının girdiği site ve e-posta: kaynak user, doğrulanmış. Boş e-posta mevcut adresi siler."""
    from app.campaign import companies
    from app.campaign.prepare import EMAIL_OK

    c = _company_or_404(company_id)
    site = body.website.strip()
    if site and "://" not in site:
        site = f"https://{site}"
    u = urlparse(site)
    if u.scheme not in ("http", "https") or "." not in u.netloc or " " in site:
        raise HTTPException(400, "Site adresi geçersiz. Örnek: https://ornek.com.tr")
    email = body.contact_email.strip().lower()
    if email and not EMAIL_OK.match(email):
        raise HTTPException(400, "E-posta adresi geçersiz.")
    companies.set_fields(c["id"], {"website": site, "contact_email": email})
    companies.mark_trusted(c["id"], "user")
    companies.refresh_email_warning({**c, "website": site, "contact_email": email})
    return companies.public(companies.get(company_id), {p["slug"]: p["name"] for p in parks.all_parks()})


class VerifyBody(BaseModel):
    slugs: list[str] = Field(default_factory=list, max_length=100)


@router.post("/verify-sites", status_code=202)
async def verify_sites(body: VerifyBody):
    """Var olan firma kayıtlarının sitelerini bir kez yeniden doğrular (boş liste: tüm parklar).
    İlerleme GET /jobs/current (kind 'verify')."""
    slugs = list(dict.fromkeys(s for s in body.slugs if isinstance(s, str) and s))
    for s in slugs:
        if not parks.get_park(s):
            raise HTTPException(404, "Teknokent bulunamadı.")
    try:
        return scan.start_verify(slugs)
    except scan.ScanBusy as exc:
        raise HTTPException(409, str(exc)) from None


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
