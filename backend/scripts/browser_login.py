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

from app.automation.browser import browser_session, profile_dir

SITES = {
    # site: (giriş sayfası, girişli olunca açılan sayfa, girişli olduğunu gösteren işaret)
    "linkedin": ("https://www.linkedin.com/login", "https://www.linkedin.com/feed/", "/feed"),
    "indeed": ("https://secure.indeed.com/auth", "https://tr.indeed.com/", None),
    "kariyernet": ("https://www.kariyer.net/giris", "https://www.kariyer.net/", None),
    "youthall": ("https://www.youthall.com/tr/login/", "https://www.youthall.com/tr/", None),
    "jobgether": ("https://jobgether.com/login", "https://jobgether.com/", None),
}


async def login(site: str) -> None:
    login_url, _, _ = SITES[site]
    async with browser_session(headless=False, lock_timeout=5) as ctx:
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        await page.goto(login_url)
        print(f"🔐 {site}: açılan pencerede giriş yap. Bitince pencereyi kapat.")
        closed = asyncio.Event()
        ctx.on("close", lambda *_: closed.set())
        await closed.wait()
    print("✅ Oturum profilde saklandı.")


async def check() -> None:
    if not profile_dir().exists():
        print("Profil yok. Önce: uv run python -m scripts.browser_login linkedin")
        return
    async with browser_session(headless=True, lock_timeout=5) as ctx:
        page = await ctx.new_page()
        for site, (_, home, marker) in SITES.items():
            try:
                await page.goto(home, wait_until="domcontentloaded", timeout=20000)
                if marker:
                    status = "girişli ✓" if marker in page.url else "giriş yok ✗"
                else:
                    cookies = await ctx.cookies(home)
                    status = f"{len(cookies)} çerez (elle kontrol et)"
            except Exception as exc:
                status = f"hata: {exc.__class__.__name__}"
            print(f"{site:12s} {status}")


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
