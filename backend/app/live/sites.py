"""Canlı giriş yapılabilen siteler: tek veri yapısı (giriş adresi, çerez adresleri, oturum kontrolü)."""

from __future__ import annotations

from urllib.parse import urlsplit

# check_url: oturum isteyen sayfa (giriş yoksa giriş sayfasına yönlenir). None: kontrol edilemez.
SITES: list[dict] = [
    {"site": "linkedin", "label": "LinkedIn", "login_url": "https://www.linkedin.com/login",
     "cookie_urls": ["https://www.linkedin.com"], "check_url": "https://www.linkedin.com/feed/"},
    {"site": "indeed", "label": "Indeed", "login_url": "https://secure.indeed.com/auth",
     "cookie_urls": ["https://secure.indeed.com", "https://www.indeed.com", "https://tr.indeed.com"],
     "check_url": "https://www.indeed.com/account/view"},
    {"site": "kariyernet", "label": "Kariyer.net", "login_url": "https://www.kariyer.net/aday/giris",
     "cookie_urls": ["https://www.kariyer.net"], "check_url": None},
    {"site": "youthall", "label": "Youthall", "login_url": "https://www.youthall.com/youth/login/",
     "cookie_urls": ["https://www.youthall.com"], "check_url": None},
]

SITE_BY_NAME = {s["site"]: s for s in SITES}
LOGIN_URLS = {s["site"]: s["login_url"] for s in SITES}


def public_sites() -> list[dict]:
    return [{k: s[k] for k in ("site", "label", "login_url", "cookie_urls")} for s in SITES]


def origin_of(url: str) -> str:
    p = urlsplit((url or "").strip())
    if p.scheme != "https" or not p.hostname:
        return ""
    return f"https://{p.netloc.lower()}"
