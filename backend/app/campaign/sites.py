"""Firma web sitesi metni: taslak denetiminde firma bilgisi olarak kullanılır.

Yalnız http/https, özel/loopback/link-local adresler reddedilir (SSRF). Sonuç kullanıcı
veritabanında önbelleklenir: başarılıda 30 gün, başarısızda (boş metin) 1 gün.
Kişisel veri log'a yazılmaz.
"""

from __future__ import annotations

import ipaddress
import re
import socket
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from app.campaign import websites
from app.platform import db

MAX_CHARS = 40000  # denetim için: menü ve alt bilgideki ürün adları dahil tüm görünür metin
OK_TTL = timedelta(days=30)
FAIL_TTL = timedelta(days=1)

# v2: tüm görünür metin (menü, başlık, meta açıklama, alt metin). Eski `company_sites` kullanılmaz.
_SCHEMA = ("CREATE TABLE IF NOT EXISTS company_site_cache (company_id TEXT PRIMARY KEY, url TEXT, "
           "text TEXT, fetched_at TEXT)")
_DROP_BLOCKS = re.compile(r"<(script|style|noscript|svg|template)\b[^>]*>.*?</\1\s*>", re.I | re.S)
_ATTR_TEXT = re.compile(r"""<(?:meta[^>]+(?:name|property)=["'](?:description|og:description|og:title|keywords)["'][^>]*"""
                        r"""content=["']([^"']{1,500})["']|img[^>]+alt=["']([^"']{1,200})["']|"""
                        r"""a[^>]+title=["']([^"']{1,200})["'])""", re.I)


def visible_text(markup: str) -> str:
    """Sayfanın görünür metni: betik ve stil atılır; menü, başlık, alt bilgi, meta açıklama ve alt
    metinler kalır (ürün adları çoğu zaman menüde geçer)."""
    from app.jobs.sources import html_to_text

    markup = markup or ""
    extra = [next((g for g in m.groups() if g), "") for m in _ATTR_TEXT.finditer(markup)]
    body = html_to_text(_DROP_BLOCKS.sub(" ", markup))
    text = "\n".join([*(e.strip() for e in extra if e.strip()), body])
    text = re.sub(r"[ \t\xa0]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n", text).strip()


def safe_url(url: str) -> str:
    """Güvenli http(s) adresi ya da ""."""
    url = (url or "").strip()
    if not url:
        return ""
    if "://" not in url:
        url = "https://" + url
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        return ""
    try:
        infos = socket.getaddrinfo(p.hostname, None)
    except OSError:
        return ""
    if not infos:
        return ""
    for info in infos:
        try:
            ip = ipaddress.ip_address(info[4][0].split("%")[0])
        except ValueError:
            return ""
        if (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved
                or ip.is_multicast or ip.is_unspecified):
            return ""
    return url


def _now() -> datetime:
    return datetime.now(timezone.utc)


def site_text(company: dict, fetch=None) -> str:
    cid = str(company.get("id") or "")
    url = safe_url(str(company.get("website") or ""))
    if not cid or not url:
        return ""
    with db.connect() as c:
        c.execute(_SCHEMA)
        row = c.execute("SELECT url, text, fetched_at FROM company_site_cache WHERE company_id=?",
                        (cid,)).fetchone()
    if row and row["url"] == url:
        try:
            age = _now() - datetime.fromisoformat(row["fetched_at"])
            if age < (OK_TTL if row["text"] else FAIL_TTL):
                return row["text"] or ""
        except ValueError:
            pass
    text = ""
    try:
        markup = (fetch or websites.fetch)(url)
        if markup:
            text = visible_text(markup)[:MAX_CHARS]
    except Exception:  # noqa: BLE001 - site okunamazsa boş metin önbelleklenir
        text = ""
    with db.connect() as c:
        c.execute(_SCHEMA)
        c.execute("INSERT OR REPLACE INTO company_site_cache (company_id, url, text, fetched_at) "
                  "VALUES (?,?,?,?)", (cid, url, text, _now().isoformat()))
    return text


def company_info(company: dict, park: dict | None = None, fetch=None) -> str:
    lines = [f"Firma: {company.get('name') or ''}"]
    sector = company.get("sector") or (park or {}).get("name") or ""
    if sector:
        lines.append(f"Sektör: {sector}")
    if company.get("description"):
        lines.append(f"Faaliyet: {company['description']}")
    if company.get("website"):
        lines.append(f"Web sitesi: {company['website']}")
    text = site_text(company, fetch)
    if text:
        lines.append(f"Web sitesi metni: {text}")
    return "\n".join(lines)
