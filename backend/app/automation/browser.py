"""Otomasyon tarayıcısı: kalıcı profil, tek kullanımlık kilit, insan hızı yardımcıları.

    async with browser_session() as context:
        page = await context.new_page()

Profil (`settings.BROWSER_PROFILE_DIR`) aynı anda yalnızca tek süreç/görev
tarafından kullanılır: süreç içinde asyncio kilidi, süreçler arası fcntl dosya
kilidi. Bu modül hiçbir zaman giriş yapmaz; giriş `scripts/browser_login.py`
ile kullanıcı tarafından elle yapılır.
"""

from __future__ import annotations

import asyncio
import sys
import os
import platform
import random
import logging
import shutil
import socket
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator

from app.config import settings

LOCK_TIMEOUT_S = 120.0

_process_lock: asyncio.Lock | None = None
_lock_loop: asyncio.AbstractEventLoop | None = None


class BrowserBusy(RuntimeError):
    """Profil başka bir görev tarafından kullanılıyor."""


def profile_dir() -> Path:
    return Path(settings.BROWSER_PROFILE_DIR).expanduser()


log = logging.getLogger(__name__)
_SINGLETON_FILES = ("SingletonLock", "SingletonCookie", "SingletonSocket")


def pid_alive(pid: int) -> bool:
    """Süreç yaşıyor mu. Windows'ta os.kill(pid, 0) CTRL_C_EVENT gönderir (kendi süreç grubunu
    keser); bu yüzden orada OpenProcess + GetExitCodeProcess kullanılır."""
    if pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return ctypes.get_last_error() == 5  # ERROR_ACCESS_DENIED: süreç var
        try:
            code = wintypes.DWORD()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return False
            return code.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def clear_stale_singleton(pdir: Path) -> bool:
    """Eski konteynerden kalan Chromium Singleton* dosyalarını siler. Silindiyse True."""
    lock = pdir / "SingletonLock"
    if not os.path.lexists(lock):
        return False
    try:
        target = os.readlink(lock)
    except OSError:
        target = ""
    host, _, pid_s = target.rpartition("-")
    stale = True
    if host == socket.gethostname() and pid_s.isdigit():
        stale = not pid_alive(int(pid_s))
    if not stale:
        return False
    log.warning("Bayat Chromium kilidi siliniyor: %s -> %s", lock, target)
    for name in _SINGLETON_FILES:
        try:
            os.unlink(pdir / name)
        except FileNotFoundError:
            pass
        except OSError:
            log.warning("Silinemedi: %s", name)
    return True


def _get_process_lock() -> asyncio.Lock:
    # asyncio.Lock bir olay döngüsüne bağlıdır; döngü değişirse yeniden oluştur.
    global _process_lock, _lock_loop
    loop = asyncio.get_running_loop()
    if _process_lock is None or _lock_loop is not loop:
        _process_lock, _lock_loop = asyncio.Lock(), loop
    return _process_lock


def resolve_channel() -> str | None:
    """x86'da kurulu Google Chrome varsa 'chrome', yoksa (ör. ARM) Playwright Chromium."""
    machine = platform.machine().lower()
    if machine in ("x86_64", "amd64") and (
        shutil.which("google-chrome") or shutil.which("google-chrome-stable")
    ):
        return "chrome"
    return None


def resolve_headless(headless: bool | None) -> bool:
    """None: ekran (DISPLAY/WAYLAND_DISPLAY) varsa görünür, yoksa görünmez."""
    if headless is not None:
        return headless
    return not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


try:
    import fcntl
except ImportError:  # Windows
    fcntl = None
try:
    import msvcrt
except ImportError:  # POSIX
    msvcrt = None


def _try_lock(fd: int) -> None:
    """Süreçler arası dışlayıcı kilit; doluysa BlockingIOError."""
    if fcntl is not None:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return
    os.lseek(fd, 0, os.SEEK_SET)
    try:
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    except OSError as exc:
        raise BlockingIOError(str(exc)) from exc


def _unlock(fd: int) -> None:
    if fcntl is not None:
        fcntl.flock(fd, fcntl.LOCK_UN)
        return
    os.lseek(fd, 0, os.SEEK_SET)
    try:
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    except OSError:
        pass


async def _acquire_file_lock(path: Path, timeout: float) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while True:
        try:
            _try_lock(fd)
            return fd
        except BlockingIOError:
            if loop.time() >= deadline:
                os.close(fd)
                raise BrowserBusy("Tarayıcı profili başka bir görev tarafından kullanılıyor.")
            await asyncio.sleep(0.5)


@asynccontextmanager
async def browser_session(headless: bool | None = None, *, lock_timeout: float = LOCK_TIMEOUT_S):
    """Kalıcı profilli Playwright bağlamı verir; çıkışta kapatıp kilidi bırakır."""
    from playwright.async_api import async_playwright

    pdir = profile_dir()
    pdir.mkdir(parents=True, exist_ok=True)
    proc_lock = _get_process_lock()
    try:
        await asyncio.wait_for(proc_lock.acquire(), lock_timeout)
    except asyncio.TimeoutError as exc:
        raise BrowserBusy("Tarayıcı profili başka bir görev tarafından kullanılıyor.") from exc
    fd = None
    try:
        fd = await _acquire_file_lock(pdir.parent / (pdir.name + ".lock"), lock_timeout)
        async with async_playwright() as pw:
            cleared = clear_stale_singleton(pdir)

            async def _launch():
                return await pw.chromium.launch_persistent_context(
                    str(pdir), headless=resolve_headless(headless), channel=resolve_channel(),
                    locale="tr-TR", viewport={"width": 1280, "height": 900},
                )

            try:
                context = await _launch()
            except Exception as exc:
                if type(exc).__name__ == "TargetClosedError" and (
                        cleared or clear_stale_singleton(pdir)):
                    context = await _launch()
                else:
                    raise
            try:
                yield context
            finally:
                await context.close()
    finally:
        if fd is not None:
            _unlock(fd)
            os.close(fd)
        proc_lock.release()


# --- İnsan hızı yardımcıları ---

async def human_pause(low: float = 1.5, high: float = 4.0) -> None:
    await asyncio.sleep(random.uniform(low, high))


async def human_scroll(page, steps: int = 4, low: float = 0.6, high: float = 1.6) -> None:
    """Sayfayı birkaç adımda, rastgele miktarlarla aşağı kaydırır."""
    for _ in range(steps):
        await page.mouse.wheel(0, random.randint(300, 800))
        await human_pause(low, high)


# --- "Giriş gerekiyor" duvarı ---

LOGIN_URL_MARKERS = ("/login", "/signin", "/uas/login", "/authwall", "/checkpoint",
                     "/auth", "/giris", "/uyelik", "accounts.google", "secure.indeed.com")
LOGIN_TEXT_MARKERS = (
    "sign in to view", "join to view", "join linkedin", "oturum aç", "giriş yap",
    "üye girişi", "log in to continue", "sign in to continue",
)


def looks_like_login_wall(url: str, text: str = "") -> bool:
    """URL ya da sayfa metni giriş duvarına benziyorsa True (saf fonksiyon)."""
    u = (url or "").lower()
    if any(m in u for m in LOGIN_URL_MARKERS):
        return True
    head = (text or "")[:3000].lower()
    return any(m in head for m in LOGIN_TEXT_MARKERS) and len(text or "") < 4000


async def is_login_wall(page) -> bool:
    try:
        text = await page.inner_text("body", timeout=3000)
    except Exception:
        text = ""
    return looks_like_login_wall(page.url, text)


# --- Oturum durumu (tarayıcı açmadan, çerez veritabanının adlarından) ---

# site: (alan adı parçası, oturum çerezi adları ya da None = bilinmiyor)
SESSION_COOKIES: dict[str, tuple[str, tuple[str, ...] | None]] = {
    "linkedin": ("linkedin.com", ("li_at",)),
    "indeed": ("indeed.com", ("PPID",)),
    "kariyernet": ("kariyer.net", None),
    "youthall": ("youthall.com", ("sessionid",)),
    "jobgether": ("jobgether.com", None),
}


def session_state(site: str, profile: Path | None = None) -> str:
    """'logged_in' | 'logged_out' | 'unknown'. Çerez DB'sini kopyalayıp yalnızca
    çerez adlarına/sürelerine bakar; değerleri okumaz, tarayıcıyı açmaz."""
    import shutil as _sh
    import sqlite3
    import tempfile
    import time

    domain, names = SESSION_COOKIES.get(site, ("", None))
    if names is None:
        return "unknown"
    pdir = profile or profile_dir()
    db = next((p for p in (pdir / "Default" / "Network" / "Cookies", pdir / "Default" / "Cookies")
               if p.exists()), None)
    if db is None:
        return "logged_out"
    now_us = int((time.time() + 11644473600) * 1_000_000)
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "Cookies"
        try:
            _sh.copy2(db, copy)
            con = sqlite3.connect(f"file:{copy}?mode=ro", uri=True)
            try:
                marks = ",".join("?" for _ in names)
                rows = con.execute(
                    f"SELECT expires_utc FROM cookies WHERE host_key LIKE ? AND name IN ({marks})",
                    (f"%{domain}", *names)).fetchall()
            finally:
                con.close()
        except Exception:
            return "unknown"
    return "logged_in" if any(r[0] == 0 or r[0] > now_us for r in rows) else "logged_out"


@asynccontextmanager
async def anonymous_page(headless: bool | None = None) -> AsyncIterator:
    """Profilsiz, geçici bir sayfa (herkese açık sayfalar için). Giriş çerezi taşımaz."""
    from playwright.async_api import async_playwright

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=resolve_headless(headless), channel=resolve_channel())
        try:
            context = await browser.new_context(locale="tr-TR", viewport={"width": 1280, "height": 900})
            yield await context.new_page()
        finally:
            await browser.close()
