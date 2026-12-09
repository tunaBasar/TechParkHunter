"""LinkedIn yalnız telefonda: sunucudaki LinkedIn oturum izlerini tek seferlik temizler (idempotent).

Her kullanıcı için (ya da --user ile tek kullanıcı):
- sunucu tarayıcı profilinden linkedin.com çerezlerini siler (browser_session kilidiyle),
- kaydedilmiş LinkedIn kontrol durumunu (son kontrol, bilinen durum, doğrulama, çerez işareti) siler,
- kullanıcının kaynak ayarında `linkedin` kaynağını kapatır.

Varsayılan kuru çalıştırmadır (yalnız sayıları yazar); değişiklik için --apply.

    uv run python -m scripts.drop_linkedin_server_session            # kuru
    uv run python -m scripts.drop_linkedin_server_session --apply
    uv run python -m scripts.drop_linkedin_server_session --apply --user 1
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
from pathlib import Path

SITE = "linkedin"
DOMAIN_RX = re.compile(r"(^|\.)linkedin\.com$", re.I)
STATE_KEYS = ("live_last_check", "live_known_state", "live_verified_at", "live_cookies_at")


def _is_linkedin(cookie: dict) -> bool:
    return bool(DOMAIN_RX.search((cookie.get("domain") or "").lstrip(".")))


async def _cookies_step(apply: bool, session_factory) -> int | str:
    from app.automation.browser import BrowserBusy, profile_dir

    if session_factory is None:
        if not profile_dir().exists():
            return 0  # profil yok: silinecek çerez yok (dizin oluşturulmaz)
        from app.automation.browser import browser_session

        session_factory = lambda: browser_session(headless=True, lock_timeout=30)  # noqa: E731
    try:
        async with session_factory() as ctx:
            n = sum(1 for c in await ctx.cookies() if _is_linkedin(c))
            if apply and n:
                await ctx.clear_cookies(domain=DOMAIN_RX)
            return n
    except BrowserBusy:
        return "tarayıcı meşgul"


def _state_step(apply: bool) -> int:
    from app.platform.settings import get_setting, set_setting

    n = 0
    for key in STATE_KEYS:
        data = get_setting(key, {}) or {}
        if isinstance(data, dict) and SITE in data:
            n += 1
            if apply:
                set_setting(key, {k: v for k, v in data.items() if k != SITE})
    return n


def _source_step(apply: bool) -> int:
    from app.config import settings
    from app.jobs.sources import load_sources, sources_path, update_source

    if not sources_path(settings.DATA_DIR).exists():
        return 0
    src = next((s for s in load_sources(settings.DATA_DIR).get("sources", []) if s.get("id") == SITE), None)
    if not src or not src.get("enabled"):
        return 0
    if apply:
        update_source(settings.DATA_DIR, SITE, {"enabled": False})
    return 1


async def drop_for_current_user(apply: bool, session_factory=None) -> dict:
    """Bağlamdaki kullanıcı için temizler; {cookies, state_keys, source_disabled} sayıları."""
    return {"cookies": await _cookies_step(apply, session_factory),
            "state_keys": _state_step(apply),
            "source_disabled": _source_step(apply)}


async def run(apply: bool, user: int | None = None, session_factory=None) -> dict:
    from app.platform import tenancy

    shared = tenancy.root_data_dir() / "shared.db"
    if not Path(shared).exists():
        with tenancy.use_legacy():
            return {"legacy": await drop_for_current_user(apply, session_factory)}
    out: dict = {}
    for uid in ([user] if user is not None else tenancy.user_ids()):
        with tenancy.use_user(uid):
            out[uid] = await drop_for_current_user(apply, session_factory)
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--apply", action="store_true", help="değişiklikleri uygula (varsayılan kuru)")
    ap.add_argument("--user", type=int, default=None, help="yalnız bu kullanıcı")
    args = ap.parse_args()
    res = asyncio.run(run(args.apply, args.user))
    print(("UYGULANDI" if args.apply else "KURU ÇALIŞTIRMA (değişiklik yok, --apply ile uygula)"))
    print(json.dumps(res, ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    main()
