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


async def check_login(context, site: str) -> tuple[bool | None, str]:
    """(logged_in, reason). reason: verified | not_logged_in | blocked | no_check | unknown."""
    url = SITE_BY_NAME[site].get("check_url")
    if not url:
        return None, "no_check"
    page = None
    try:
        page = await context.new_page()
        resp = await page.goto(url, wait_until="domcontentloaded", timeout=20000)
        if resp is None:
            return None, "unknown"
        title = ""
        try:
            title = (await page.title() or "").lower()
        except Exception:
            pass
        if resp.status == 403 or any(m in title for m in BLOCK_TITLE_MARKERS):
            return None, "blocked"
        if resp.status >= 400:
            return None, "unknown"
        final = page.url.lower()
        if any(m in final for m in LOGIN_MARKERS):
            return False, "not_logged_in"
        return True, "verified"
    except Exception as exc:
        log.info("Giriş durumu kontrol edilemedi: %s", type(exc).__name__)
        return None, "unknown"
    finally:
        if page is not None:
            try:
                await page.close()
            except Exception:
                pass


async def check_logged_in(context, site: str) -> bool | None:
    return (await check_login(context, site))[0]


async def import_cookies(site: str, cookies: list[dict], *, headless: bool | None = None) -> dict:
    """BrowserBusy fırlatabilir. Dönüş: {added, logged_in, reason}."""
    from app.automation.browser import browser_session

    async with browser_session(headless=headless, lock_timeout=5) as ctx:
        await ctx.add_cookies(cookies)
        logged_in, reason = await check_login(ctx, site)
    log.info("Çerezler eklendi: site=%s adet=%d", site, len(cookies))
    return {"added": len(cookies), "logged_in": logged_in, "reason": reason}
