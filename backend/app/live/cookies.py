"""Mobil WebView'dan gelen çerezleri kalıcı tarayıcı profiline ekler.

Çerez DEĞERLERİ asla log'a yazılmaz, yanıtta dönmez, veritabanına yazılmaz.
"""

from __future__ import annotations

import logging
import re

from app.live.sites import SITE_BY_NAME, origin_of

log = logging.getLogger(__name__)

MAX_COOKIES = 200
MAX_NAME = 256
MAX_VALUE = 8192
_NAME_RX = re.compile(r"^[^\s;=,\x00-\x1f\x7f]+$")
_BAD_VALUE_RX = re.compile(r"[;\x00-\x1f\x7f]")
LOGIN_MARKERS = ("/login", "/signin", "/uas/login", "/authwall", "/checkpoint", "/auth", "/giris",
                 "/uyelik", "accounts.google")
# Siteye özel işaretler (son adresin yol kısmında aranır); yoksa LOGIN_MARKERS kullanılır.
SITE_LOGIN_MARKERS = {
    "linkedin": ("/login", "/uas/login", "/authwall", "/checkpoint", "/signup"),
    "youthall": ("/login", "/accounts/login", "/youth/login", "accounts.google"),
    "kariyernet": ("/aday/giris", "/giris", "/uyelik"),
    "secretcv": ("/giris-yap", "/giris", "/uye-girisi"),
}
LAST_CHECK_KEY = "live_last_check"
_SECRETISH_RX = re.compile(r"(?i)(li_at|jsessionid|token|cookie|bearer|session)[=:\s]+\S+")


def validate(site: str, cookies: list[dict]) -> tuple[list[dict], int]:
    """(kabul edilen playwright çerezleri, reddedilen sayısı)."""
    allowed = {origin_of(u) for u in SITE_BY_NAME[site]["cookie_urls"]}
    ok: list[dict] = []
    rejected = 0
    for c in cookies[:MAX_COOKIES]:
        name, value, url = c.get("name"), c.get("value"), origin_of(str(c.get("url") or ""))
        if (not isinstance(name, str) or not isinstance(value, str) or url not in allowed
                or not name or len(name) > MAX_NAME or not _NAME_RX.match(name)
                or len(value) > MAX_VALUE or _BAD_VALUE_RX.search(value)):
            rejected += 1
            continue
        ok.append({"name": name, "value": value, "url": url})
    rejected += max(0, len(cookies) - MAX_COOKIES)
    return ok, rejected


BLOCK_TITLE_MARKERS = ("cloudflare", "security check", "bir dakika", "just a moment", "attention required")


def _short_error(exc: Exception) -> str:
    """Çerez/belirteç içermeyen kısa hata metni."""
    text = " ".join(str(exc).split())
    text = _SECRETISH_RX.sub(r"\1=***", text)
    return f"{type(exc).__name__}: {text[:160]}"


async def _check_once(context, site: str, url: str) -> tuple[bool | None, str, bool]:
    """(logged_in, reason, retryable)."""
    page = None
    try:
        page = await context.new_page()
        resp = await page.goto(url, wait_until="domcontentloaded", timeout=20000)
        if resp is None:
            return None, "error", True
        title = ""
        try:
            title = (await page.title() or "").lower()
        except Exception:
            pass
        if resp.status == 403 or any(m in title for m in BLOCK_TITLE_MARKERS):
            return None, "blocked", False
        if resp.status >= 500:
            return None, "error", True
        if resp.status >= 400:
            return None, "error", False
        final = page.url.lower()
        markers = SITE_LOGIN_MARKERS.get(site, LOGIN_MARKERS)
        if any(m in final for m in markers):
            return False, "not_logged_in", False
        return True, "verified", False
    except Exception as exc:
        log.info("Giriş durumu kontrol edilemedi: site=%s %s", site, _short_error(exc))
        return None, "error", True
    finally:
        if page is not None:
            try:
                await page.close()
            except Exception:
                pass


async def check_login(context, site: str) -> tuple[bool | None, str]:
    """(logged_in, reason). reason: verified | not_logged_in | blocked | no_check | error.

    Geçici hatada (Playwright hatası/zaman aşımı, 5xx) bir kez yeniden dener. Sonuç `last_check`
    olarak kullanıcının ayarlarına yazılır.
    """
    info = SITE_BY_NAME[site]
    url = info.get("check_url")
    if not url or info.get("check") != "server":
        res: tuple[bool | None, str] = (None, "no_check")
    else:
        logged_in, reason, retry = await _check_once(context, site, url)
        if retry:
            logged_in, reason, _ = await _check_once(context, site, url)
        res = (logged_in, reason)
    save_last_check(site, *res)
    return res


def save_last_check(site: str, logged_in: bool | None, reason: str) -> dict:
    from datetime import datetime, timezone

    from app.platform.settings import get_setting, set_setting

    entry = {"at": datetime.now(timezone.utc).isoformat(), "logged_in": logged_in, "reason": reason}
    try:
        data = dict(get_setting(LAST_CHECK_KEY, {}) or {})
        data[site] = entry
        set_setting(LAST_CHECK_KEY, data)
    except Exception as exc:
        log.warning("last_check saklanamadı: %s", type(exc).__name__)
    return entry


COOKIES_KEY = "live_cookies_at"


def mark_cookies_imported(site: str) -> None:
    """Yalnızca zaman damgası saklanır (çerez değeri asla)."""
    from datetime import datetime, timezone

    from app.platform.settings import get_setting, set_setting

    try:
        data = dict(get_setting(COOKIES_KEY, {}) or {})
        data[site] = datetime.now(timezone.utc).isoformat()
        set_setting(COOKIES_KEY, data)
    except Exception as exc:
        log.warning("Çerez işareti saklanamadı: %s", type(exc).__name__)


def cookies_marked() -> dict:
    from app.platform.settings import get_setting

    return dict(get_setting(COOKIES_KEY, {}) or {})


def load_last_checks() -> dict:
    from app.platform.settings import get_setting

    return dict(get_setting(LAST_CHECK_KEY, {}) or {})


async def check_logged_in(context, site: str) -> bool | None:
    return (await check_login(context, site))[0]


async def import_cookies(site: str, cookies: list[dict], *, headless: bool | None = None) -> dict:
    """BrowserBusy fırlatabilir. Dönüş: {added, logged_in, reason}."""
    from app.automation.browser import browser_session

    async with browser_session(headless=headless, lock_timeout=5) as ctx:
        await ctx.add_cookies(cookies)
        mark_cookies_imported(site)
        logged_in, reason = await check_login(ctx, site)
    log.info("Çerezler eklendi: site=%s adet=%d", site, len(cookies))
    return {"added": len(cookies), "logged_in": logged_in, "reason": reason}
