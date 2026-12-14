"""Canlı giriş yapılabilen siteler: tek veri yapısı (giriş adresi, çerez adresleri, oturum kontrolü)."""

from __future__ import annotations

from urllib.parse import urlsplit

INDEED_NOTE = ("Indeed, sunucu tarayıcısını güvenlik kontrolünde durduruyor; Indeed ilanları iş alarmı "
               "e-postalarından gelir, başvuruyu telefondan yap.")

LINKEDIN_NOTE = ("LinkedIn oturumu yalnız telefonda kalır; sunucu LinkedIn çerezlerini saklamaz. "
                 "LinkedIn ilanları telefondan herkese açık arama sayfalarıyla toplanır.")

KARIYERNET_MARKERS = {
    "url": "https://www.kariyer.net/",
    "logged_out": [
        {"name": "not_login_area", "selector": '[data-test="main-menu-not-login-container"]'},
        {"name": "login_link", "selector": 'a[href="/aday/giris"]'},
        {"name": "login_text", "text": "giris yap / uye ol"},
    ],
    "logged_in": [
        {"name": "profile_area", "selector": '[data-test="main-menu-profile-container"],[data-test="main-menu-mobile-profile-container"]'},
        {"name": "logout_button", "selector": '[data-test="main-menu-logout"]'},
        {"name": "account_link", "selector": 'a[href="/hesabim"]'},
    ],
}

# check_url: oturum isteyen sayfa (giriş yoksa giriş sayfasına yönlenir). None: kontrol edilemez.
# check: "server" (sunucu tarayıcısı kontrol eder) | "phone" (yalnız telefon) | "none" (güvenilir adres yok).
# Kontrol adresleri robots.txt'e uyar ve oturumsuz açılınca giriş sayfasına yönlenir (2026-12-08 denemesi).
# member_url: yalnız üyelerin görebildiği sayfa; telefon oturumu bununla kontrol edilir. Oturumsuz curl ile
# giriş sayfasına yönlendirdiği doğrulandı (2026-12-14). None: doğrulanamadı, oturum hep "bilinmiyor".
#   linkedin /feed/ -> /uas/login, indeed myjobs /applied -> secure.indeed.com/account/login,
#   youthall /tr/youth/applications/ -> /login, toptalent /basvurularim -> /Home/Index?ReturnUrl=.
#   secretcv /kariyer-yolu/profil -> /giris-yap, techcareer /account/applications/jobs -> /auth/sign-in,
#   anbeankampus /ucretsiz-cv-indir/ -> /giris?next=... (302, form).
#   kariyernet: üye sayfaları robots.txt'te yasak, izinli adaylar (/basvurularim, /favori-ilanlarim) 404; null.
# marker_check: member_url olmayan sitede herkese açık, robots'un izin verdiği sayfadaki oturum işaretleri.
#   {url, logged_out: [işaret], logged_in: [işaret]}; işaret {name, selector} ya da {name, text}. text Türkçe
#   karakterleri katlanmış küçük harf ("giris yap"); telefon sayfa metnini aynı biçimde katlar. Karar
#   (mobile weblogin/nav markerVerdict): logged_in var ve logged_out yok -> açık; tersi -> yok; ikisi/hiçbiri -> bilinmiyor.
# session_cookies: güvenilir bilinen oturum çerezi adları (yalnız varlık kontrolü, değer okunmaz).
SITES: list[dict] = [
    # LinkedIn yalnız telefonda: veri merkezi IP'sinden kullanılan li_at iptal ediliyor (2026-12-09).
    # Sunucu çerez saklamaz, kontrol etmez, tazelemez; ilanlar telefonda jobs-guest sayfalarından gelir.
    {"site": "linkedin", "member_url": "https://www.linkedin.com/feed/", "session_cookies": ["li_at"], "label": "LinkedIn", "login_url": "https://www.linkedin.com/login",
     "cookie_urls": ["https://www.linkedin.com"], "check_url": None, "note": LINKEDIN_NOTE,
     "server_reachable": False, "phone_collect": True, "check": "phone",
     "domains": ["linkedin.com"], "store_cookies": False},
    {"site": "indeed", "member_url": "https://myjobs.indeed.com/applied", "label": "Indeed", "login_url": "https://secure.indeed.com/auth",
     "cookie_urls": ["https://secure.indeed.com", "https://www.indeed.com", "https://tr.indeed.com"],
     "check_url": None, "remote_login": False, "note": INDEED_NOTE,
     "server_reachable": False, "phone_collect": True, "check": "phone",
     "domains": ["indeed.com"], "store_cookies": False},
    # /tum-ozgecmisler robots.txt'te yasak; robots'a uyan oturumlu bir aday sayfası bulunamadı.
    # Ana sayfa işaretleri (2026-12-14): oturumsuz işaretler curl ile ana sayfanın SSR çıktısında doğrulandı.
    # Oturumlu işaretler sitenin kendi paketinden (aday-spage.mncdn.com Knet_05fda29.js): Header bileşeni
    # `user ? HeaderProfileArea : HeaderNotLoginArea`; HeaderProfileArea data-test "main-menu-profile-container"
    # (mobil "main-menu-mobile-profile-container"), HeaderProfileDropdown "Çıkış Yap" düğmesi data-test
    # "main-menu-logout", loginArea.linkList ilk bağlantı href "/hesabim". Oturumsuz ana sayfada üçü de yok.
    {"site": "kariyernet", "member_url": None, "marker_check": KARIYERNET_MARKERS, "label": "Kariyer.net", "login_url": "https://www.kariyer.net/aday/giris",
     "cookie_urls": ["https://www.kariyer.net"], "check_url": None,
     "server_reachable": True, "phone_collect": False, "check": "none"},
    # Oturumsuz: /tr/youth/applications/ -> /login (302).
    {"site": "youthall", "member_url": "https://www.youthall.com/tr/youth/applications/", "label": "Youthall", "login_url": "https://www.youthall.com/youth/login/",
     "cookie_urls": ["https://www.youthall.com"],
     "check_url": "https://www.youthall.com/tr/youth/applications/",
     "server_reachable": True, "phone_collect": False, "check": "server"},
    # /hesabim robots.txt'te yasak; /kariyer-yolu/profil izinli ve oturumsuz /giris-yap'a yönlenir.
    {"site": "secretcv", "member_url": "https://www.secretcv.com/kariyer-yolu/profil", "label": "Secretcv", "login_url": "https://www.secretcv.com/giris-yap",
     "cookie_urls": ["https://www.secretcv.com"], "check_url": None,
     "server_reachable": True, "phone_collect": False, "check": "none"},
    # Genç yetenek siteleri: ilanlar sunucuda herkese açık listeden toplanır, oturum yalnız telefonda kalır
    # (uygulama içi başvuru için). Sunucuya çerez gönderilmez. Adresler 2026-12-14 curl ile denendi.
    {"site": "techcareer", "member_url": "https://www.techcareer.net/account/applications/jobs", "label": "Techcareer", "login_url": "https://www.techcareer.net/auth/sign-in",
     "cookie_urls": ["https://www.techcareer.net"], "check_url": None,
     "server_reachable": True, "phone_collect": False, "check": "phone",
     "domains": ["techcareer.net"], "store_cookies": False},
    # Toptalent girişi ana sayfadaki pencerede açılır; ayrı giriş sayfası yok (/giris, /login 404).
    {"site": "toptalent", "member_url": "https://toptalent.co/basvurularim", "label": "Toptalent", "login_url": "https://toptalent.co/",
     "cookie_urls": ["https://toptalent.co"], "check_url": None,
     "server_reachable": True, "phone_collect": False, "check": "phone",
     "domains": ["toptalent.co"], "store_cookies": False},
    {"site": "anbeankampus", "member_url": "https://anbeankampus.co/ucretsiz-cv-indir/", "label": "Anbean Kampüs", "login_url": "https://anbeankampus.co/giris",
     "cookie_urls": ["https://anbeankampus.co"], "check_url": None,
     "server_reachable": True, "phone_collect": False, "check": "phone",
     "domains": ["anbeankampus.co"], "store_cookies": False},
]

SITE_BY_NAME = {s["site"]: s for s in SITES}
LOGIN_URLS = {s["site"]: s["login_url"] for s in SITES}


INVITES_OFF = "LinkedIn davetleri şimdilik kapalı (sunucuda LinkedIn oturumu yok)."


def linkedin_server_enabled() -> bool:
    """Sunucu LinkedIn oturumunu kullanabilir mi (İK araması, davet gönderimi). Şimdilik hayır."""
    return bool(SITE_BY_NAME["linkedin"].get("server_reachable"))


def public_sites() -> list[dict]:
    return [{**{k: s[k] for k in ("site", "label", "login_url", "cookie_urls")},
             "remote_login": s.get("remote_login", True), "note": s.get("note", ""),
             **{k: s[k] for k in ("server_reachable", "phone_collect", "check")},
             "store_cookies": s.get("store_cookies", True),
             "member_url": s.get("member_url"), "marker_check": s.get("marker_check"), "session_cookies": list(s.get("session_cookies") or [])}
            for s in SITES]


def origin_of(url: str) -> str:
    p = urlsplit((url or "").strip())
    if p.scheme != "https" or not p.hostname:
        return ""
    return f"https://{p.netloc.lower()}"
