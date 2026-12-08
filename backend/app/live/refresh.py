"""Günlük oturum tazeleme (kullanıcı kapsamlı zamanlayıcı işi).

`check: "server"` olan ve çerezi aktarılmış her site günde en fazla bir kez, 09:00-22:00 arasında
rastgele bir saatte yoklanır. Son 20 saatte doğrulanmış kontrol varsa atlanır; 429 (rate_limited)
alan site 24 saat yoklanmaz. Doğrulanmıştan çıkışa geçişte push `cookies.check_login` içinde gider.
"""

from __future__ import annotations

import logging
import random
from datetime import datetime, timedelta, timezone

from app.live import cookies as ck
from app.live.sites import SITES

log = logging.getLogger(__name__)
WINDOW_START_MIN, WINDOW_END_MIN = 9 * 60, 22 * 60


def refresh_times(now: datetime | None = None) -> list[str]:
    """Kullanıcı ve güne göre sabit, 09:00-22:00 arası tek rastgele saat."""
    from app.platform import tenancy

    d = (now or datetime.now()).date()
    m = random.Random(f"refresh:{tenancy.current_user_id()}:{d}").randrange(WINDOW_START_MIN, WINDOW_END_MIN)
    return [f"{m // 60:02d}:{m % 60:02d}"]


def due_sites(now: datetime | None = None) -> list[str]:
    now = now or datetime.now(timezone.utc)
    marked = ck.cookies_marked()
    out = []
    for s in SITES:
        site = s["site"]
        if s.get("check") != "server" or not s.get("check_url") or site not in marked:
            continue
        if ck.rate_limited_recently(site, now):
            continue
        v = ck.last_verified(site)
        if v is not None and now - v < timedelta(hours=ck.VERIFIED_FRESH_HOURS):
            continue
        out.append(site)
    return out


async def refresh_job() -> list[str]:
    """Bağlamdaki kullanıcı için vadesi gelen siteleri kontrol eder. Kontrol edilen siteleri döner."""
    from app.automation.browser import BrowserBusy, browser_session
    from app.live import sessions as live_sessions_mod

    sites = due_sites()
    if not sites:
        return []
    done: list[str] = []
    try:
        await live_sessions_mod.manager.free_for_login()
        async with browser_session(headless=live_sessions_mod.HEADLESS, lock_timeout=5) as ctx:
            for site in sites:
                await ck.check_login(ctx, site)
                done.append(site)
    except (BrowserBusy, live_sessions_mod.ApplySessionOpen):
        log.info("Oturum tazeleme ertelendi: tarayıcı meşgul")
    except Exception as exc:
        log.warning("Oturum tazeleme hata verdi: %s", type(exc).__name__)
    return done
