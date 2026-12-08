"""Canlı oturumlar: sunucu tarayıcısı + CDP ekran akışı + kullanıcı girdisi.

Bir oturum açıkken `browser_session` kilidi oturumda kalır (toplayıcılar
`BrowserBusy` alır). Oturum boşta kalınca (`live_idle_minutes`, varsayılan 15;
giriş oturumları `live_login_idle_minutes`, varsayılan 3) kapanır. Kullanıcının yazdığı metin (şifre olabilir) asla log'a yazılmaz.

Otomasyonun kendisi bu modülde sayfaya tıklamaz; dokunma/klavye olayları yalnızca
kullanıcının canlı görünümdeki girdisinden üretilir (CDP Input.*).
"""

from __future__ import annotations

import asyncio
import base64
import logging
import re
import time
import uuid
from pathlib import Path

log = logging.getLogger(__name__)

HEADLESS: bool | None = None  # None: ekran varsa görünür (sunucuda Xvfb). Testte True.
VIEWPORT = {"width": 1280, "height": 900}

from app.live.sites import LOGIN_URLS  # noqa: E402  (tek kaynak: sites.SITES)

APPLIED_PATTERNS = [
    r"başvurunuz (alındı|iletildi|gönderildi|tamamlandı|başarıyla)", r"başvurun (alındı|gönderildi|iletildi)",
    r"başvurunuz için teşekkür", r"başvuru(nuz)? başarıyla", r"application (was |has been )?(submitted|received|sent)",
    r"thank(s| you) for (applying|your application)", r"your application (was|has been) (sent|submitted|received)",
    r"we('ve| have) received your application", r"application complete",
]
_APPLIED_RX = [re.compile(p, re.I) for p in APPLIED_PATTERNS]
APPLIED_URL_MARKERS = ("/thank", "/thanks", "/confirmation", "application-submitted", "/applied", "/success")

KEYS = {"Enter": ("Enter", "Enter", 13, "\r"), "Tab": ("Tab", "Tab", 9, ""),
        "Backspace": ("Backspace", "Backspace", 8, ""), "Escape": ("Escape", "Escape", 27, ""),
        # Gezinme tuşları: metin üretmez, form göndermez.
        "ArrowUp": ("ArrowUp", "ArrowUp", 38, ""), "ArrowDown": ("ArrowDown", "ArrowDown", 40, ""),
        "ArrowLeft": ("ArrowLeft", "ArrowLeft", 37, ""), "ArrowRight": ("ArrowRight", "ArrowRight", 39, ""),
        "Home": ("Home", "Home", 36, ""), "End": ("End", "End", 35, ""),
        "PageUp": ("PageUp", "PageUp", 33, ""), "PageDown": ("PageDown", "PageDown", 34, "")}


def applied_hits(url: str, text: str) -> set[str]:
    hits = {rx.pattern for rx in _APPLIED_RX if rx.search(text or "")}
    u = (url or "").lower()
    hits |= {m for m in APPLIED_URL_MARKERS if m in u}
    return hits


def idle_seconds(kind: str = "fill") -> float:
    """Giriş oturumları kısa (`live_login_idle_minutes`, 3), başvuru oturumları uzun (`live_idle_minutes`, 15)."""
    key, default = ("live_login_idle_minutes", 3) if kind == "login" else ("live_idle_minutes", 15)
    try:
        from app.platform.settings import get_setting

        return float(get_setting(key, default)) * 60
    except Exception:
        return default * 60.0


class LiveSession:
    def __init__(self, kind: str, url: str, *, packet: dict | None = None, site: str = ""):
        from app.platform.tenancy import current_user_id

        self.owner = current_user_id()  # oturum sahibine bağlı; başkası 404 görür
        self.id = uuid.uuid4().hex[:12]
        self.kind = kind
        self.url = url
        self.site = site
        self.packet = packet
        self.packet_id = (packet or {}).get("id")
        self.state = "starting"
        self.reason = ""
        self.report: dict = {}
        self.created_at = time.time()
        self.last_active = time.time()
        self.page = None
        self.context = None
        self.cdp = None
        self.viewers: set[asyncio.Queue] = set()
        self._closed = asyncio.Event()
        self._ready = asyncio.Event()
        self._task: asyncio.Task | None = None
        self._screencasting = False
        self._frame_meta: dict = {}
        self._baseline: set[str] = set()
        self.error: Exception | None = None
        self._stack: list = []

    # --- dışa açık bilgi ---
    def info(self) -> dict:
        return {"id": self.id, "kind": "apply" if self.kind == "fill" else self.kind, "site": self.site, "packet_id": self.packet_id,
                "state": self.state, "reason": self.reason, "url": self.page.url if self.page else self.url,
                "report": self.report, "viewers": len(self.viewers),
                "created_at": self.created_at, "last_active": self.last_active,
                "idle_timeout_s": idle_seconds(self.kind)}

    def touch(self) -> None:
        self.last_active = time.time()

    async def _broadcast_state(self) -> None:
        msg = {"type": "state", "state": self.state, "reason": self.reason}
        for q in list(self.viewers):
            try:
                q.put_nowait(("text", msg))
            except asyncio.QueueFull:
                pass

    async def set_state(self, state: str, reason: str = "") -> None:
        self.state, self.reason = state, reason
        await self._broadcast_state()

    # --- yaşam döngüsü ---
    async def start(self, timeout: float = 90) -> None:
        self._task = asyncio.create_task(self._run())
        done, _ = await asyncio.wait({self._task, asyncio.create_task(self._ready.wait())},
                                     timeout=timeout, return_when=asyncio.FIRST_COMPLETED)
        if self.error:
            raise self.error
        if not self._ready.is_set():
            await self.close()
            raise TimeoutError("Tarayıcı açılamadı.")

    async def _run(self) -> None:
        from app.automation.browser import browser_session

        try:
            async with browser_session(headless=HEADLESS, lock_timeout=10) as ctx:
                self.context = ctx
                page = ctx.pages[0] if ctx.pages else await ctx.new_page()
                await page.set_viewport_size(VIEWPORT)
                self._stack = [page]
                page.on("close", lambda: asyncio.ensure_future(self._page_closed(page)))
                await self._attach(page)
                ctx.on("page", lambda p: asyncio.ensure_future(self._new_page(p)))
                self._ready.set()
                worker = asyncio.create_task(self._work())
                watcher = asyncio.create_task(self._watch())
                await self._closed.wait()
                for t in (worker, watcher):
                    t.cancel()
                await asyncio.gather(worker, watcher, return_exceptions=True)
        except Exception as exc:  # BrowserBusy dahil
            self.error = exc
            self.state, self.reason = "error", str(exc)[:200]
            log.warning("Canlı oturum hatası: %s", type(exc).__name__)
        finally:
            self._closed.set()
            self._ready.set()
            if self.state != "error":
                self.state = "closed"
            await self._broadcast_state()
            for q in list(self.viewers):
                try:
                    q.put_nowait(("close", None))
                except asyncio.QueueFull:
                    pass

    async def _new_page(self, page) -> None:
        """Açılır pencere/sekme: akış ve girdi ona geçer; kapanınca öncekine dönülür."""
        try:
            self._stack.append(page)
            page.on("close", lambda: asyncio.ensure_future(self._page_closed(page)))
            try:
                await page.set_viewport_size(VIEWPORT)
            except Exception:
                pass
            await self._attach(page)
        except Exception as exc:
            log.warning("Yeni pencereye geçilemedi: %s", type(exc).__name__)

    async def _page_closed(self, page) -> None:
        if page in self._stack:
            self._stack.remove(page)
        if self.page is not page or self._closed.is_set():
            return
        while self._stack and self._stack[-1].is_closed():
            self._stack.pop()
        if not self._stack:
            return
        try:
            await self._attach(self._stack[-1])
        except Exception as exc:
            log.warning("Önceki sayfaya dönülemedi: %s", type(exc).__name__)

    async def _attach(self, page) -> None:
        """Yeni sekme açıldıysa (ör. harici başvuru) akışı ona taşı."""
        old = self.cdp
        self.page = page
        self.cdp = await self.context.new_cdp_session(page)
        self.cdp.on("Page.screencastFrame", self._on_frame)
        if old is not None:
            try:
                await old.detach()
            except Exception:
                pass
        if self._screencasting:
            self._screencasting = False
            await self.ensure_screencast()

    async def _work(self) -> None:
        try:
            await self.page.goto(self.url, wait_until="domcontentloaded", timeout=45000)
        except Exception as exc:
            await self.set_state("needs_user", f"Sayfa açılamadı: {type(exc).__name__}")
            return
        if self.kind == "login":
            await self.set_state("waiting_user", "Telefondan giriş yap; bitince oturumu kapat.")
            return
        await self._fill()

    async def _fill(self) -> None:
        from app.apply.applicant import get_applicant
        from app.apply.filler import fill_form
        from app.apply.packets import packets_dir
        from app.automation.browser import is_login_wall

        await self.set_state("filling", "Form dolduruluyor…")
        p = self.packet or {}
        if await is_login_wall(self.page):
            await self.set_state("needs_user", "Giriş gerekli: giriş yapıp formu kendin aç ya da önce Kaynaklar'dan giriş yap.")
        else:
            files = {"cv": p.get("cv_path")}
            if p.get("cover_letter"):
                cover = packets_dir() / f"{p['id']}_cover_letter.txt"
                cover.parent.mkdir(parents=True, exist_ok=True)
                cover.write_text(p["cover_letter"], encoding="utf-8")
                files["cover"] = str(cover)
            try:
                self.report = await fill_form(self.page, get_applicant(), p, files)
                await self.set_state(self.report["state"], self.report["reason"])
            except Exception as exc:
                log.exception("Form doldurma hatası")
                await self.set_state("needs_user", f"Doldurma yarıda kaldı ({type(exc).__name__}); kontrol sende.")
        try:
            self._baseline = applied_hits(self.page.url, await self.page.inner_text("body", timeout=3000))
        except Exception:
            self._baseline = set()
        try:
            from app.platform.push import send_push

            await asyncio.to_thread(send_push, "Form hazır",
                                    f"{p.get('company', '')} · {p.get('title', '')}: kontrol edip Başvur'a sen bas.",
                                    f"/canli/{self.id}")
        except Exception:
            log.warning("Push gönderilemedi")

    async def _watch(self) -> None:
        """Boşta kapanma ve başvuru algılama."""
        while not self._closed.is_set():
            await asyncio.sleep(2)
            if time.time() - self.last_active > idle_seconds(self.kind):
                log.info("Canlı oturum boşta kaldı, kapatılıyor: %s", self.id)
                self._closed.set()
                return
            if self.kind == "fill" and self.packet_id and self.state in ("ready", "needs_user"):
                await self.check_applied()

    async def check_applied(self) -> bool:
        try:
            text = await self.page.inner_text("body", timeout=3000)
        except Exception:
            return False
        new = applied_hits(self.page.url, text) - self._baseline
        if not new:
            return False
        from app.apply.packets import mark_applied

        await mark_applied(self.packet_id, via="auto")
        await self.set_state("applied", "Başvuru gönderildi olarak kaydedildi.")
        return True

    async def close(self) -> None:
        self._closed.set()
        if self._task:
            try:
                await asyncio.wait_for(asyncio.shield(self._task), 20)
            except Exception:
                pass

    # --- ekran akışı ---
    async def ensure_screencast(self) -> None:
        if self._screencasting or self.cdp is None:
            return
        self._screencasting = True
        await self.cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 60,
                                                     "maxWidth": VIEWPORT["width"], "maxHeight": VIEWPORT["height"],
                                                     "everyNthFrame": 1})

    async def stop_screencast(self) -> None:
        if self._screencasting and self.cdp is not None:
            self._screencasting = False
            try:
                await self.cdp.send("Page.stopScreencast")
            except Exception:
                pass

    def _on_frame(self, params: dict) -> None:
        self._frame_meta = params.get("metadata") or {}
        data = base64.b64decode(params.get("data", ""))
        for q in list(self.viewers):
            if q.qsize() > 2:  # yavaş istemci: eski kareyi at
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                q.put_nowait(("bytes", data))
            except asyncio.QueueFull:
                pass
        cdp = self.cdp
        if cdp is not None:
            asyncio.ensure_future(cdp.send("Page.screencastFrameAck", {"sessionId": params.get("sessionId")}))

    # --- kullanıcı girdisi (yalnızca canlı görünümden) ---
    def _css_size(self) -> tuple[float, float]:
        m = self._frame_meta
        w = m.get("deviceWidth") or VIEWPORT["width"]
        h = m.get("deviceHeight") or VIEWPORT["height"]
        return float(w), float(h)

    async def handle_input(self, msg: dict) -> None:
        """{type: tap|scroll|text|key}. Metin değeri asla log'a yazılmaz."""
        self.touch()
        if self.cdp is None:
            return
        t = msg.get("type")
        w, h = self._css_size()
        send = self.cdp.send
        if t == "tap":
            x = max(0.0, min(1.0, float(msg.get("x", 0)))) * w
            y = max(0.0, min(1.0, float(msg.get("y", 0)))) * h
            await send("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y})
            for kind in ("mousePressed", "mouseReleased"):
                await send("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left",
                                                        "clickCount": 1})
        elif t == "scroll":
            dy = max(-3000.0, min(3000.0, float(msg.get("dy", 0))))
            await send("Input.dispatchMouseEvent", {"type": "mouseWheel", "x": w / 2, "y": h / 2,
                                                    "deltaX": 0, "deltaY": dy})
        elif t == "text":
            value = str(msg.get("value", ""))[:5000]
            if value:
                await send("Input.insertText", {"text": value})
        elif t == "key":
            k = KEYS.get(str(msg.get("key")))
            if not k:
                return
            key, code, vk, text = k
            down = {"type": "keyDown", "key": key, "code": code, "windowsVirtualKeyCode": vk,
                    "nativeVirtualKeyCode": vk}
            if text:
                down["text"] = text
            await send("Input.dispatchKeyEvent", down)
            await send("Input.dispatchKeyEvent", {"type": "keyUp", "key": key, "code": code,
                                                  "windowsVirtualKeyCode": vk, "nativeVirtualKeyCode": vk})


class ApplySessionOpen(Exception):
    """Açık başvuru oturumu tarayıcıyı tutuyor (HTTP 409)."""


class LiveManager:
    """Oturumlar sahibine bağlıdır: get/list/close yalnız bağlamdaki kullanıcının
    oturumlarını görür. Tek tarayıcı kilidi globaldir; başka kullanıcının açık
    oturumu varken yeni oturum açılamaz (409)."""

    def __init__(self):
        self.sessions: dict[str, LiveSession] = {}

    @staticmethod
    def _me():
        from app.platform.tenancy import current_user_id

        return current_user_id()

    def _mine(self) -> list[LiveSession]:
        me = self._me()
        return [s for s in self.sessions.values() if s.owner == me]

    def _others_open(self) -> bool:
        me = self._me()
        return any(s.owner != me and not s._closed.is_set() for s in self.sessions.values())

    def get(self, sid: str) -> LiveSession | None:
        s = self.sessions.get(sid)
        if s is None or s.owner != self._me():
            return None
        return s  # kapanmış oturum bilgi için kalır

    def list(self) -> list[dict]:
        self._prune()
        return [s.info() for s in self._mine()]

    def _prune(self) -> None:
        now = time.time()
        for sid, s in list(self.sessions.items()):
            if s._closed.is_set() and now - s.last_active > 3600:
                self.sessions.pop(sid, None)

    async def _close_open(self) -> None:
        for s in self._mine():
            if not s._closed.is_set():
                await s.close()

    def has_open_apply(self) -> bool:
        return any(s.kind != "login" and not s._closed.is_set() for s in self._mine())

    async def close_login_sessions(self) -> None:
        """Açık kind=login oturumlarını kapatır (tarayıcıyı bırakırlar). Başvuru oturumlarına dokunmaz."""
        for s in self._mine():
            if s.kind == "login" and not s._closed.is_set():
                await s.close()

    def _check_others(self) -> None:
        if self._others_open():
            raise ApplySessionOpen(OTHER_USER_MSG)

    async def free_for_login(self) -> None:
        """Giriş/çerez işlemi için tarayıcıyı boşalt: giriş oturumları kapanır, başvuru oturumu
        varsa dokunulmaz ve `ApplySessionOpen` (409) fırlatılır."""
        self._check_others()
        await self.close_login_sessions()
        if self.has_open_apply():
            raise ApplySessionOpen(APPLY_OPEN_MSG)

    async def open(self, kind: str, url: str, *, packet: dict | None = None, site: str = "") -> LiveSession:
        if kind == "login":
            await self.free_for_login()
        else:
            self._check_others()
            await self._close_open()  # tek tarayıcı profili: yeni başvuru eski oturumu kapatır
        s = LiveSession(kind, url, packet=packet, site=site)
        self.sessions[s.id] = s
        try:
            await s.start()
        except Exception:
            self.sessions.pop(s.id, None)
            raise
        return s

    async def close(self, sid: str) -> bool:
        s = self.get(sid)
        if not s:
            return False
        await s.close()
        return True

    def close_user_sessions_nowait(self, user_id: int) -> None:
        """Hesap silinirken: kullanıcının oturumlarını kapatır (döngü yoksa yalnız listeden düşer)."""
        for sid, s in list(self.sessions.items()):
            if s.owner != user_id:
                continue
            self.sessions.pop(sid, None)
            try:
                asyncio.get_running_loop().create_task(s.close())
            except RuntimeError:
                pass

    async def shutdown(self) -> None:
        for s in list(self.sessions.values()):
            if not s._closed.is_set():
                await s.close()


APPLY_OPEN_MSG = "Açık bir başvuru oturumu var"
OTHER_USER_MSG = "Tarayıcı şu an başka bir kullanıcının canlı oturumunda; biraz sonra tekrar dene."

manager = LiveManager()


def cover_path(packet_id: str) -> Path:
    from app.apply.packets import packets_dir

    return packets_dir() / f"{packet_id}_cover_letter.txt"
