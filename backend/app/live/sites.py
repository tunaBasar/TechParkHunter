"""Canlı giriş yapılabilen siteler: tek veri yapısı (giriş adresi, çerez adresleri, oturum kontrolü)."""

from __future__ import annotations

from urllib.parse import urlsplit

INDEED_NOTE = ("Indeed, sunucu tarayıcısını güvenlik kontrolünde durduruyor; Indeed ilanları iş alarmı "
               "e-postalarından gelir, başvuruyu telefondan yap.")

# check_url: oturum isteyen sayfa (giriş yoksa giriş sayfasına yönlenir). None: kontrol edilemez.
# check: "server" (sunucu tarayıcısı kontrol eder) | "phone" (yalnız telefon) | "none" (güvenilir adres yok).
# Kontrol adresleri robots.txt'e uyar ve oturumsuz açılınca giriş sayfasına yönlenir (2026-12-08 denemesi).
SITES: list[dict] = [
    {"site": "linkedin", "label": "LinkedIn", "login_url": "https://www.linkedin.com/login",
     "cookie_urls": ["https://www.linkedin.com"], "check_url": "https://www.linkedin.com/feed/",
     "server_reachable": True, "phone_collect": False, "check": "server"},
    {"site": "indeed", "label": "Indeed", "login_url": "https://secure.indeed.com/auth",
     "cookie_urls": ["https://secure.indeed.com", "https://www.indeed.com", "https://tr.indeed.com"],
     "check_url": None, "remote_login": False, "note": INDEED_NOTE,
     "server_reachable": False, "phone_collect": True, "check": "phone",
     "domains": ["indeed.com"]},
    # /tum-ozgecmisler robots.txt'te yasak; robots'a uyan oturumlu bir aday sayfası bulunamadı.
    {"site": "kariyernet", "label": "Kariyer.net", "login_url": "https://www.kariyer.net/aday/giris",
     "cookie_urls": ["https://www.kariyer.net"], "check_url": None,
     "server_reachable": True, "phone_collect": False, "check": "none"},
    # Oturumsuz: /tr/youth/applications/ -> /login (302).
    {"site": "youthall", "label": "Youthall", "login_url": "https://www.youthall.com/youth/login/",
     "cookie_urls": ["https://www.youthall.com"],
     "check_url": "https://www.youthall.com/tr/youth/applications/",
     "server_reachable": True, "phone_collect": False, "check": "server"},
    # /hesabim robots.txt'te yasak; robots'a uyan oturumlu sayfa bulunamadı.
    {"site": "secretcv", "label": "Secretcv", "login_url": "https://www.secretcv.com/giris-yap",
     "cookie_urls": ["https://www.secretcv.com"], "check_url": None,
     "server_reachable": True, "phone_collect": False, "check": "none"},
]

SITE_BY_NAME = {s["site"]: s for s in SITES}
LOGIN_URLS = {s["site"]: s["login_url"] for s in SITES}


def public_sites() -> list[dict]:
    return [{**{k: s[k] for k in ("site", "label", "login_url", "cookie_urls")},
             "remote_login": s.get("remote_login", True), "note": s.get("note", ""),
             **{k: s[k] for k in ("server_reachable", "phone_collect", "check")}} for s in SITES]


def origin_of(url: str) -> str:
    p = urlsplit((url or "").strip())
    if p.scheme != "https" or not p.hostname:
        return ""
    return f"https://{p.netloc.lower()}"
