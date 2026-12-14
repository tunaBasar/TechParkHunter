"""Paylaş menüsünden gelen URL: normalize, herkese açık sayfayı bir kez çek, JSON-LD JobPosting ayrıştır.

Giriş isteyen siteler (LinkedIn, Indeed, Kariyer.net, Secretcv) çekilmez; paylaşılan başlık/metin kullanılır.
"""

from __future__ import annotations

import ipaddress
import logging
import re
import socket
from urllib.parse import urljoin, urlparse

import httpx

from app.jobs.collectors.common import apply_ld, clean, ldjson_jobposting
from app.jobs.htmlq import parse_html
from app.jobs.manual import MAX_TEXT, ManualJobError, external_id_for, normalize_url, readable_text
from app.jobs.models import JobPosting

log = logging.getLogger(__name__)

FETCH_TIMEOUT = 10.0
MAX_BYTES = 2 * 1024 * 1024
MAX_REDIRECTS = 3
NO_FETCH_HOSTS = {"linkedin.com": "LinkedIn", "indeed.com": "Indeed", "kariyer.net": "Kariyer.net",
                  "secretcv.com": "Secretcv"}


class PageTooLarge(Exception):
    pass


def blocked_site(url: str) -> str | None:
    host = (urlparse(url).hostname or "").lower()
    for dom, label in NO_FETCH_HOSTS.items():
        if host == dom or host.endswith("." + dom):
            return label
    return None


def host_is_private(host: str) -> bool:
    if not host or host == "localhost" or host.endswith((".local", ".internal", ".localhost")):
        return True
    try:
        infos = [ipaddress.ip_address(host)]
    except ValueError:
        try:
            infos = [ipaddress.ip_address(a[4][0]) for a in socket.getaddrinfo(host, None)]
        except OSError:
            return False  # çözülemiyor: zaten çekilemez
    return any(i.is_private or i.is_loopback or i.is_link_local or i.is_reserved or i.is_multicast for i in infos)


def make_client() -> httpx.AsyncClient:  # testlerde sahte taşıyıcıyla değiştirilir
    return httpx.AsyncClient(timeout=FETCH_TIMEOUT, follow_redirects=False,
                             headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) Chrome/131 Safari/537.36"})


async def fetch_page(url: str) -> str:
    """Tek GET (en çok 3 yönlendirme, her adımda ana makine denetimi). 2 MB aşılırsa PageTooLarge."""
    async with make_client() as client:
        cur = url
        for _ in range(MAX_REDIRECTS + 1):
            p = urlparse(cur)
            if p.scheme not in ("http", "https") or host_is_private(p.hostname or ""):
                raise ManualJobError("Bu adres çekilemez.")
            if blocked_site(cur):
                raise ManualJobError("Bu site giriş istiyor, sayfa çekilmedi.")
            async with client.stream("GET", cur) as r:
                if r.is_redirect and r.headers.get("location"):
                    cur = urljoin(cur, r.headers["location"])
                    continue
                r.raise_for_status()
                if int(r.headers.get("content-length") or 0) > MAX_BYTES:
                    raise PageTooLarge()
                buf = bytearray()
                async for chunk in r.aiter_bytes():
                    buf += chunk
                    if len(buf) > MAX_BYTES:
                        raise PageTooLarge()
                return bytes(buf).decode(r.encoding or "utf-8", errors="replace")
        raise ManualJobError("Çok fazla yönlendirme.")


_ATS_PATTERNS = [
    (re.compile(r"^Job Application for (?P<t>.+) at (?P<c>[^@|]+?)$"), "greenhouse"),
    (re.compile(r"^(?P<t>.+?) @ (?P<c>[^@|]+?)$"), "ashby"),
]
_DASH_HOSTS = ("lever.co", "ashbyhq.com", "workable.com")


def parse_ats_title(raw: str, url: str = "") -> tuple[str, str]:
    """Bilinen ATS başlık kalıplarından (başlık, şirket); kalıp tutmazsa (ham, '')."""
    raw = clean(raw or "")
    for rx, _ in _ATS_PATTERNS:
        m = rx.match(raw)
        if m:
            return clean(m["t"]), clean(m["c"])
    host = (urlparse(url).hostname or "").lower()
    if any(host == d or host.endswith("." + d) for d in _DASH_HOSTS):
        lever = host.endswith("lever.co")
        parts = raw.split(" - ", 1) if lever else raw.rsplit(" - ", 1)
        if len(parts) == 2 and all(x.strip() for x in parts):
            if lever:  # "{company} - {title}"
                return clean(parts[1]), clean(parts[0])
            return clean(parts[0]), clean(parts[1])  # Ashby/Workable "{title} - {company}"
    return raw, ""


def _from_html(html: str, base: JobPosting) -> JobPosting:
    """Sayfa bilgisi (JSON-LD > og:title > <title>) başlık ve şirketi doldurur; base başlığı yer tutucudur."""
    root = parse_html(html)
    ld = ldjson_jobposting(root)
    job = base
    if ld:
        job = apply_ld(base, ld)
        if clean(ld.get("title") or ""):
            return job.model_copy(update={"title": clean(ld["title"])})
    ptitle, body = readable_text(html)
    upd = {}
    if not ld and body and len(body) >= 80:
        upd["description"] = body[:MAX_TEXT]
    if ptitle:
        t, c = parse_ats_title(ptitle, base.url)
        if t:
            upd["title"] = t[:300]
        if c and not job.company:
            upd["company"] = c
    if not job.company and not upd.get("company"):
        site = root.find("meta", property="og:site_name")
        if site and clean(site.get("content") or ""):
            upd["company"] = clean(site.get("content"))
    return job.model_copy(update=upd)


# Ayrıntı ayrıştırıcısı herkese açık sayfada çalışan iş siteleri: paylaşılan bağlantı onunla doldurulur.
SHARED_SITE_PARSERS = ("techcareer", "toptalent", "anbeankampus")


def _site_detail(html: str, url: str, base: JobPosting) -> JobPosting | None:
    """Bilinen iş sitesinin ilan sayfasıysa o sitenin parse_detail'i; değilse None."""
    from app.jobs.manual import SITE_PARSERS, detect_site

    site = detect_site(url)
    if site not in SHARED_SITE_PARSERS:
        return None
    try:
        job = SITE_PARSERS[site].parse_detail(html, base)
    except Exception as exc:  # noqa: BLE001  biçim değiştiyse genel okuyucuya düşülür
        log.info("Paylaşılan %s sayfası ayrıştırılamadı: %s", site, type(exc).__name__)
        return None
    if len(job.description) < 80:
        return None
    return job.model_copy(update={"source": base.source, "external_id": base.external_id, "url": base.url,
                                  "tags": list(dict.fromkeys([*job.tags, f"kaynak:{site}"]))})


async def build_shared_job(url: str, title: str = "", text: str = "", fetch=fetch_page) -> JobPosting:
    url = (url or "").strip()
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.netloc:
        raise ManualJobError("Geçersiz URL (http/https ile başlamalı).")
    norm = normalize_url(url)
    title, text = (title or "").strip(), (text or "").strip()
    label = blocked_site(url)
    base = JobPosting(source="shared", external_id=external_id_for(url, ""), url=norm,
                      title=title[:300] if label and title else (f"{label} ilanı" if label else "İlan"), description=text[:MAX_TEXT])
    if label:
        return base
    try:
        html = await fetch(norm)
    except PageTooLarge:
        html = ""
        log.info("Paylaşılan sayfa 2 MB sınırını aştı")
    except Exception as exc:
        html = ""
        log.info("Paylaşılan sayfa çekilemedi: %s", type(exc).__name__)
    job = _site_detail(html, url, base) if html else None
    if job is None:
        job = _from_html(html, base) if html else base
    if not title and not text and not html:
        raise ManualJobError("Sayfa okunamadı. Başlık ya da ilan metni de paylaşmalısın.")
    if title and job.title == "İlan":  # sayfadan başlık çıkmadı: istemci başlığı
        job = job.model_copy(update={"title": title[:300]})
    if text and len(text) > len(job.description):
        job = job.model_copy(update={"description": text[:MAX_TEXT]})
    return job
