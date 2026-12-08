"""apply + live uç noktaları. main.py'ye `apply_routes.include(app)` ile bağlanır."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Literal, Optional

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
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
    app.include_router(live_router, prefix="/api/live", tags=["live"])


def init() -> None:
    from app.live.logmask import install

    install()  # uvicorn erişim günlüğünde ?token=*** maskesi
    pk.init()
    applicant_mod.register_portability()


async def shutdown() -> None:
    from app.live.sessions import manager

    await manager.shutdown()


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
        return {"values": applicant_mod.set_applicant(values), "fields": applicant_mod.schema()}
    except ValueError as exc:
        raise HTTPException(422, str(exc))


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


class FillBody(BaseModel):
    confirm_company_duplicate: bool = False


@router.post("/packets/{packet_id}/fill")
async def fill_packet(packet_id: str, body: Optional[FillBody] = None):
    from app.apply.filler import prepare_url, site_of
    from app.automation.browser import BrowserBusy
    from app.live.sessions import manager

    p = _packet_or_404(packet_id)
    if p["status"] != "ready":
        raise HTTPException(409, "Paket hazır değil." if p["status"] != "applied" else "Bu ilana zaten başvuruldu.")
    if pk.already_applied_job(p["job_id"]):
        raise HTTPException(409, "Bu ilana zaten başvuruldu.")
    if p.get("company_duplicate") and not (body and body.confirm_company_duplicate):
        raise HTTPException(409, f"{p['company']} şirketine daha önce başvurulmuş. Devam etmek için açıkça onayla "
                                 "(confirm_company_duplicate).")
    url = prepare_url(p.get("apply_url") or "")
    if not url:
        raise HTTPException(422, "İlanın başvuru adresi yok.")
    from app.live.sessions import ApplySessionOpen

    try:
        s = await manager.open("fill", url, packet=p, site=site_of(url))
    except (BrowserBusy, ApplySessionOpen) as exc:
        raise HTTPException(409, str(exc))
    except Exception as exc:
        raise HTTPException(502, f"Tarayıcı açılamadı: {type(exc).__name__}")
    return {"session_id": s.id, "state": s.state}


@router.post("/packets/{packet_id}/applied")
async def packet_applied(packet_id: str):
    _packet_or_404(packet_id)
    return await pk.mark_applied(packet_id, via="manual")


# --- Canlı görünüm ----------------------------------------------------------------

@live_router.get("/sessions")
async def live_sessions():
    from app.live.sessions import manager

    return manager.list()


class LoginBody(BaseModel):
    site: Literal["linkedin", "indeed", "kariyernet", "youthall", "secretcv"]


@live_router.post("/login")
async def live_login(body: LoginBody):
    from app.automation.browser import BrowserBusy
    from app.live.sessions import LOGIN_URLS, ApplySessionOpen, manager
    from app.live.sites import SITE_BY_NAME

    site_info = SITE_BY_NAME[body.site]
    if site_info.get("remote_login") is False:
        raise HTTPException(400, site_info.get("note") or "Bu site için uzaktan giriş desteklenmiyor.")
    try:
        s = await manager.open("login", LOGIN_URLS[body.site], site=body.site)
    except (BrowserBusy, ApplySessionOpen) as exc:
        raise HTTPException(409, str(exc))
    except Exception as exc:
        raise HTTPException(502, f"Tarayıcı açılamadı: {type(exc).__name__}")
    return {"session_id": s.id, "state": s.state}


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

    checks, marked = load_last_checks(), cookies_marked()
    out = []
    for s in SITES:
        last = checks.get(s["site"])
        out.append({"site": s["site"], "cookies_present": s["site"] in marked or bool(isinstance(last, dict) and last.get("logged_in")),
                    "last_check": last if isinstance(last, dict) else None,
                    "needs_reconnect": ck.needs_reconnect(s["site"], last, marked)})
    return out


@live_router.post("/sites/{site}/check")
async def live_site_check(site: str):
    from app.automation.browser import BrowserBusy, browser_session
    from app.live import cookies as ck
    from app.live import sessions as live_sessions_mod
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
        await live_sessions_mod.manager.free_for_login()
        async with browser_session(headless=live_sessions_mod.HEADLESS, lock_timeout=5) as ctx:
            logged_in, reason = await ck.check_login(ctx, site)
    except live_sessions_mod.ApplySessionOpen as exc:
        raise HTTPException(409, str(exc))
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
    from app.live import sessions as live_sessions_mod
    from app.live.sites import SITE_BY_NAME

    if body.site not in SITE_BY_NAME:
        raise HTTPException(400, "Bilinmeyen site.")
    if not body.cookies:
        raise HTTPException(400, "Çerez listesi boş.")
    good, rejected = ck.validate(body.site, [c.model_dump() for c in body.cookies])
    if not good:
        raise HTTPException(400, "Geçerli çerez yok (adres bu siteye ait değil ya da biçim hatalı).")
    try:
        await live_sessions_mod.manager.free_for_login()  # açık giriş oturumları tarayıcıyı bırakır
        res = await ck.import_cookies(body.site, good, headless=live_sessions_mod.HEADLESS)
    except live_sessions_mod.ApplySessionOpen as exc:
        raise HTTPException(409, str(exc))
    except BrowserBusy:
        raise HTTPException(409, "Tarayıcı şu an meşgul, birazdan tekrar dene")
    except Exception as exc:
        raise HTTPException(502, f"Çerezler eklenemedi: {type(exc).__name__}")
    return {"ok": True, "site": body.site, "added": res["added"], "logged_in": res["logged_in"],
            "reason": res.get("reason", "error"), "rejected": rejected}


@live_router.get("/{session_id}")
async def live_info(session_id: str):
    from app.live.sessions import manager

    s = manager.get(session_id)
    if not s:
        raise HTTPException(404, "Oturum bulunamadı.")
    return s.info()


@live_router.delete("/{session_id}")
async def live_close(session_id: str):
    from app.live.sessions import manager

    if not await manager.close(session_id):
        raise HTTPException(404, "Oturum bulunamadı.")
    return {"ok": True}


def _ws_user_ctx(token: str | None):
    """WS `?token=` belirtecini kullanıcı bağlamına çözer; geçersizse None."""
    from app.config import settings
    from app.platform import auth

    user = auth.user_for_token(token)
    if user is not None:
        return auth.context_for_user(user["id"])
    if not settings.AUTH_REQUIRED:
        return auth._fallback_ctx()
    return None


def _ws_authorized(token: str | None) -> bool:
    return _ws_user_ctx(token) is not None


@live_router.websocket("/{session_id}")
async def live_ws(ws: WebSocket, session_id: str):
    from app.live.sessions import manager

    # Önce accept: accept'siz close handshake'i 403 yapar, istemci gerçek kodu (4401/4404) göremez.
    await ws.accept()
    from app.platform import tenancy

    ctx = _ws_user_ctx(ws.query_params.get("token"))
    if ctx is None:
        await ws.close(code=4401)
        return
    tenancy.set_current(ctx)  # bu WS görevinin bağlamı: oturum sahibi denetimi
    s = manager.get(session_id)
    if not s or s._closed.is_set():
        await ws.close(code=4404)
        return
    q: asyncio.Queue = asyncio.Queue(maxsize=8)
    s.viewers.add(q)
    s.touch()
    await ws.send_text(json.dumps({"type": "state", "state": s.state, "reason": s.reason}))
    try:
        await s.ensure_screencast()
    except Exception:
        log.warning("Ekran akışı başlatılamadı")

    async def sender():
        while True:
            kind, data = await q.get()
            if kind == "bytes":
                await ws.send_bytes(data)
            elif kind == "text":
                await ws.send_text(json.dumps(data, ensure_ascii=False))
            else:
                await ws.close()
                return

    send_task = asyncio.create_task(sender())
    try:
        while True:
            raw = await ws.receive_text()
            try:
                msg = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(msg, dict):
                continue
            try:
                await s.handle_input(msg)
            except Exception as exc:  # girdi değeri log'a yazılmaz
                log.warning("Canlı girdi işlenemedi: %s", type(exc).__name__)
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        send_task.cancel()
        s.viewers.discard(q)
        if not s.viewers:
            try:
                await s.stop_screencast()
            except Exception:
                pass
