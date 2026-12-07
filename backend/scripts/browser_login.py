"""Otomasyonun kullandığı tarayıcı profiline tek seferlik giriş.

Toplayıcılar ve form doldurucu, `data/browser_profile/` altındaki ayrı bir
tarayıcı profilini kullanır (senin günlük Chrome profilin değil). Bu betik o
profili görünür bir pencerede açar; siteye kendin giriş yaparsın (2FA/CAPTCHA
dahil), pencereyi kapatınca oturum profilde kalır. Şifren hiçbir yere
yazılmaz; yapay zeka bu profile yalnızca araçlar üzerinden, oturumu görmeden
erişir.

    uv run python -m scripts.browser_login linkedin     # giriş penceresi
    uv run python -m scripts.browser_login --check      # tüm sitelerde oturum var mı (görünmez)
"""

import argparse
import asyncio
import shutil
from pathlib import Path

from playwright.async_api import async_playwright

from app.config import settings

PROFILE_DIR = Path(settings.DATA_DIR) / "browser_profile"

SITES = {
    # site: (giriş sayfası, girişli olunca açılan sayfa, girişli olduğunu gösteren işaret)
    "linkedin": ("https://www.linkedin.com/login", "https://www.linkedin.com/feed/", "/feed"),
    "indeed": ("https://secure.indeed.com/auth", "https://tr.indeed.com/", None),
    "kariyernet": ("https://www.kariyer.net/giris", "https://www.kariyer.net/", None),
    "youthall": ("https://www.youthall.com/tr/login/", "https://www.youthall.com/tr/", None),
    "jobgether": ("https://jobgether.com/login", "https://jobgether.com/", None),
}


def _channel() -> str | None:
    # Sistemde Google Chrome varsa onu kullan (siteler paketli Chromium'a göre
    # daha az şüphelenir); yoksa Playwright'ın Chromium'u.
    return "chrome" if shutil.which("google-chrome") or shutil.which("google-chrome-stable") else None


async def login(site: str) -> None:
    login_url, _, _ = SITES[site]
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as pw:
        ctx = await pw.chromium.launch_persistent_context(
            str(PROFILE_DIR), headless=False, channel=_channel(), locale="tr-TR",
            viewport={"width": 1280, "height": 900},
        )
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        await page.goto(login_url)
        print(f"🔐 {site}: açılan pencerede giriş yap. Bitince pencereyi kapat.")
        closed = asyncio.Event()
        ctx.on("close", lambda *_: closed.set())
        await closed.wait()
    print("✅ Oturum profilde saklandı.")


async def check() -> None:
    if not PROFILE_DIR.exists():
        print("Profil yok. Önce: uv run python -m scripts.browser_login linkedin")
        return
    async with async_playwright() as pw:
        ctx = await pw.chromium.launch_persistent_context(str(PROFILE_DIR), headless=True,
                                                          channel=_channel())
        page = await ctx.new_page()
        for site, (_, home, marker) in SITES.items():
            try:
                await page.goto(home, wait_until="domcontentloaded", timeout=20000)
                url = page.url
                if marker:
                    status = "girişli ✓" if marker in url else "giriş yok ✗"
                else:
                    cookies = await ctx.cookies(home)
                    status = f"{len(cookies)} çerez (elle kontrol et)"
            except Exception as exc:
                status = f"hata: {exc.__class__.__name__}"
            print(f"{site:12s} {status}")
        await ctx.close()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("site", nargs="?", choices=sorted(SITES))
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    if args.check:
        asyncio.run(check())
    elif args.site:
        asyncio.run(login(args.site))
    else:
        ap.error("site adı ya da --check gerekli")


if __name__ == "__main__":
    main()
