"""apply + live uç noktaları. main.py'ye `apply_routes.include(app)` ile bağlanır."""

from __future__ import annotations

import logging
from typing import Literal, Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.apply import applicant as applicant_mod
from app.apply import packets as pk

log = logging.getLogger(__name__)
router = APIRouter()
live_router = APIRouter()


def include(app) -> None:
    app.include_router(router, prefix="/api", tags=["apply"])
    from app.apply.fill_routes import router as fill_router

    app.include_router(fill_router, prefix="/api", tags=["fill"])
    from app.apply.batch_routes import router as batch_router

    app.include_router(batch_router, prefix="/api", tags=["batch"])
    app.include_router(live_router, prefix="/api/live", tags=["live"])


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


# --- Canlı uçlar: çerez ve site uçları ---

@live_router.get("/sites")
async def live_sites():
    from app.live.sites import public_sites

    return public_sites()


@live_router.get("/sites/status")
async def live_sites_status():
    """Tarayıcı açmaz: çerez var mı + son kontrol sonucu (kullanıcı DB'sinden)."""
    from app.live import cookies as ck
    from app.live.cookies import cookies_marked, load_last_checks
    from app.live.sites import SITES

    from app.platform.activity import site_last_collect

    checks, marked, collects = load_last_checks(), cookies_marked(), site_last_collect()
    out = []
    for s in SITES:
        lc = collects.get(s["site"])
        lc = lc if isinstance(lc, dict) else None
        if s.get("store_cookies") is False:  # yalnız telefon: sunucu oturum durumu tutmaz
            out.append({"site": s["site"], "cookies_present": False, "last_check": None,
                        "needs_reconnect": False, "last_collect": lc})
            continue
        last = checks.get(s["site"])
        out.append({"site": s["site"], "cookies_present": s["site"] in marked or bool(isinstance(last, dict) and last.get("logged_in")),
                    "last_check": last if isinstance(last, dict) else None,
                    "needs_reconnect": ck.needs_reconnect(s["site"], last, marked), "last_collect": lc})
    return out


class CheckLogIn(BaseModel):
    site: str = Field(max_length=40)
    result: Literal["logged_in", "not_logged_in", "blocked", "unknown"]
    reason: str = Field(default="", max_length=200)
    final_host: str = Field(default="", max_length=300)
    final_path: str = Field(default="", max_length=2000)
    flags: dict = Field(default_factory=dict)
    markers: list = Field(default_factory=list, max_length=40)


@live_router.post("/check-log")
async def live_check_log_add(body: CheckLogIn):
    """Telefonun oturum kontrolü özeti; kullanıcı başına son 50. Çerez değeri ve sorgu dizesi yazılmaz."""
    from app.live import checklog
    from app.live.sites import SITES

    if body.site not in {s["site"] for s in SITES}:
        raise HTTPException(400, "Bilinmeyen site")
    checklog.add(body.site, body.result, body.reason, body.final_host, body.final_path, body.flags, body.markers)
    return {"ok": True}


@live_router.get("/check-log")
async def live_check_log_list():
    from app.live import checklog

    return checklog.recent()


@live_router.post("/sites/{site}/check")
async def live_site_check(site: str):
    from app.automation.browser import BrowserBusy, browser_session
    from app.live import cookies as ck
    from app.live import runtime
    from app.live.sites import SITE_BY_NAME

    info = SITE_BY_NAME.get(site)
    if info is None:
        raise HTTPException(404, "Bilinmeyen site.")
    if info["check"] == "phone" or not info["server_reachable"]:
        raise HTTPException(409, f"{info['label']} sunucudan kontrol edilemez, giriş durumu telefonda kontrol edilir.")
    if info["check"] == "none" or not info.get("check_url"):
        logged_in, reason = None, "no_check"
        ck.save_last_check(site, logged_in, reason)
        return {"site": site, "logged_in": logged_in, "reason": reason, "cached": False}
    cached = ck.cached_check(site)
    if cached is not None:
        return cached
    try:
        async with browser_session(headless=runtime.HEADLESS, lock_timeout=5) as ctx:
            logged_in, reason = await ck.check_login(ctx, site)
    except BrowserBusy:
        raise HTTPException(409, "Tarayıcı şu an meşgul, birazdan tekrar dene")
    except Exception as exc:
        raise HTTPException(502, f"Kontrol yapılamadı: {type(exc).__name__}")
    return {"site": site, "logged_in": logged_in, "reason": reason, "cached": False}


class CookieItem(BaseModel):
    name: str = Field(max_length=256)
    value: str = Field(max_length=8192)
    url: str = Field(max_length=300)


class CookiesBody(BaseModel):
    site: str
    cookies: list[CookieItem] = Field(max_length=500)
    user_agent: str | None = Field(default=None, max_length=500)  # şimdilik yok sayılır


@live_router.post("/cookies")
async def live_cookies(body: CookiesBody):
    from app.automation.browser import BrowserBusy
    from app.live import cookies as ck
    from app.live import runtime
    from app.live.sites import SITE_BY_NAME

    if body.site not in SITE_BY_NAME:
        raise HTTPException(400, "Bilinmeyen site.")
    if SITE_BY_NAME[body.site].get("store_cookies") is False:
        # Eski uygulamalar bozulmasın: 200, ama çerez saklanmaz, tarayıcı açılmaz.
        return {"ok": True, "site": body.site, "added": 0, "stored": False, "logged_in": None,
                "reason": "phone_only", "rejected": 0}
    if not body.cookies:
        raise HTTPException(400, "Çerez listesi boş.")
    good, rejected = ck.validate(body.site, [c.model_dump() for c in body.cookies])
    if not good:
        raise HTTPException(400, "Geçerli çerez yok (adres bu siteye ait değil ya da biçim hatalı).")
    try:
        res = await ck.import_cookies(body.site, good, headless=runtime.HEADLESS)
    except BrowserBusy:
        raise HTTPException(409, "Tarayıcı şu an meşgul, birazdan tekrar dene")
    except Exception as exc:
        raise HTTPException(502, f"Çerezler eklenemedi: {type(exc).__name__}")
    return {"ok": True, "site": body.site, "added": res["added"], "stored": True, "logged_in": res["logged_in"],
            "reason": res.get("reason", "error"), "rejected": rejected}
