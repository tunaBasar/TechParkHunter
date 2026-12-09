"""Toplayıcı sitelerin (WWR, RemoteOK, Jobgether) ilanları için gerçek başvuru adresini çözer.

Bu siteler ilanı kendi sayfasında gösterir, form şirketin ATS'indedir (Greenhouse, Lever...).
Çözüm sırası:
1. İlan sayfasındaki başvuru bağlantısı (Jobgether `applyUrl`, açık "Apply" bağlantısı).
2. Şirketin herkese açık ATS ilan panosu (Greenhouse, Lever, Ashby) başlık eşleşmesiyle.
3. İlan metnindeki ATS ilan bağlantısı.
Çözülemezse None döner, eski değer korunur. Ağ çağrıları sınırlıdır: zaman aşımı, boyut
sınırı, istekler arası bekleme. Testler `fetch`'i değiştirir; gerçek siteye gitmez.
"""

from __future__ import annotations

import asyncio
import html as htmllib
import json
import logging
import re
import urllib.request
from html.parser import HTMLParser
from urllib.parse import urlparse

from app.ats.engine import fold

log = logging.getLogger(__name__)

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"
PAGE_TIMEOUT = 10
PAGE_MAX_BYTES = 1_500_000
BOARD_MAX_BYTES = 8_000_000
DEFAULT_DELAY = 1.0
PER_RUN_CAP = 25

AGGREGATORS = {"weworkremotely.com": "wwr", "remoteok.com": "remoteok", "remoteok.io": "remoteok",
               "jobgether.com": "jobgether"}
ATS_HOSTS = re.compile(r"(^|\.)(greenhouse\.io|lever\.co|ashbyhq\.com|workable\.com|smartrecruiters\.com|"
                       r"myworkdayjobs\.com|bamboohr\.com|recruitee\.com|jobvite\.com|teamtailor\.com|"
                       r"breezy\.hr|personio\.(de|com)|rippling\.com|pinpointhq\.com)$")
APPLY_WORDS = re.compile(r"\b(apply|başvur)", re.I)


def _host(url: str) -> str:
    h = (urlparse(url or "").hostname or "").lower()
    return h[4:] if h.startswith("www.") else h


def site_of(url: str) -> str | None:
    h = _host(url)
    for dom, name in AGGREGATORS.items():
        if h == dom or h.endswith("." + dom):
            return name
    return None


def is_resolved(apply_url: str) -> bool:
    """Gerçek başvuru adresi mi (boş değil, http(s), toplayıcı sitesi değil)."""
    p = urlparse(apply_url or "")
    return p.scheme in ("http", "https") and bool(p.hostname) and site_of(apply_url) is None


def eligible(job) -> bool:
    return site_of(getattr(job, "url", "") or "") is not None and not is_resolved(job.apply_url)


# --- Ağ ---------------------------------------------------------------------------------

def fetch(url: str, max_bytes: int = PAGE_MAX_BYTES, timeout: int = PAGE_TIMEOUT) -> bytes | None:
    """Sınırlı GET (zaman aşımı + boyut). Hata/404'te None. Testler bunu değiştirir."""
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read(max_bytes + 1)
    except Exception as exc:  # noqa: BLE001 - ağ hatası çözümü durdurmaz
        log.info("Başvuru adresi çözümü: %s alınamadı (%s)", url, exc)
        return None
    return body if len(body) <= max_bytes else None


# --- Sayfa ayrıştırma -------------------------------------------------------------------

class _Anchors(HTMLParser):
    def __init__(self):
        super().__init__()
        self.items: list[dict] = []
        self._cur: dict | None = None

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self._cur = {"attrs": dict(attrs), "text": ""}
            self.items.append(self._cur)

    def handle_endtag(self, tag):
        if tag == "a":
            self._cur = None

    def handle_data(self, data):
        if self._cur is not None:
            self._cur["text"] += data


def _external(href: str, base_url: str) -> str | None:
    href = htmllib.unescape((href or "").strip())
    if not href.startswith(("http://", "https://")):
        return None
    if site_of(href) is not None or site_of(base_url) == site_of(href):
        return None
    return href


def apply_link_from_page(page: str, site: str, page_url: str = "") -> str | None:
    if site == "jobgether":
        m = re.search(r"&#34;applyUrl&#34;:&#34;(.*?)&#34;|\"applyUrl\":\"(.*?)\"", page)
        if m:
            url = _external(m.group(1) or m.group(2), page_url)
            if url:
                return url
    parser = _Anchors()
    parser.feed(page)
    for a in parser.items:
        attrs = a["attrs"]
        classes = attrs.get("class") or ""
        if "locked" in classes:  # WWR: oturumsuz kullanıcıya kilitli düğme
            continue
        role = attrs.get("data-role") or attrs.get("data_role") or ""
        text = " ".join(a["text"].split())
        if role.startswith("apply") or APPLY_WORDS.search(text) or "apply" in classes:
            url = _external(attrs.get("href"), page_url)
            if url:
                return url
    return None


def ats_link_from_text(text: str) -> str | None:
    for href in re.findall(r"https?://[^\s\"'<>)]+", htmllib.unescape(text or "")):
        host = _host(href)
        if ATS_HOSTS.search(host) and len([x for x in urlparse(href).path.split("/") if x]) >= 2:
            return href.rstrip(".,;")
    return None


# --- ATS panoları -----------------------------------------------------------------------

_LEGAL = re.compile(r"\b(inc|llc|ltd|gmbh|corp|corporation|co|plc|limited|company)\b")
_REGION = {"remote", "remotely", "us", "usa", "uk", "emea", "apac", "latam", "worldwide", "anywhere",
           "global", "eu", "europe", "canada", "hybrid"}


def _company_words(company: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", _LEGAL.sub(" ", fold(company or "")))


def _norm_company(company: str) -> str:
    return "".join(_company_words(company))


def _slugs(company: str) -> list[str]:
    words = _company_words(company)
    out = []
    for s_ in ("".join(words), "-".join(words)):
        if s_ and s_ not in out:
            out.append(s_)
    return out


def _norm_title(t: str) -> str:
    """Küçük harf, noktalama yok, "Remote"/bölge ekleri atılmış."""
    words = re.findall(r"[a-z0-9+#]+", fold(t or ""))
    return " ".join(w for w in words if w not in _REGION)


def _json(url: str, cache: dict):
    if url in cache:
        return cache[url]
    body = fetch(url, BOARD_MAX_BYTES)
    try:
        data = json.loads(body) if body else None
    except ValueError:
        data = None
    cache[url] = data
    return data


async def _sleep(delay: float) -> None:
    if delay > 0:
        await asyncio.sleep(delay)


async def board_lookup(company: str, title: str, cache: dict, delay: float = 0) -> dict | None:
    """Şirketin KENDİ Greenhouse/Lever/Ashby panosunda tam başlık eşleşmesi.

    Korumalar: pano slug'ı şirket adından türetilir (Greenhouse'ta ayrıca panonun
    `company_name` alanı şirket adıyla eşleşmelidir); başlık normalize tam eşleşmeli;
    aynı panoda birden çok aday varsa ya da yalnız benzerlik varsa çözülmez.
    Dönüş: {"url", "board_title", "board"} ya da None."""
    want = _norm_title(title)
    if not want or not _norm_company(company):
        return None
    for slug in _slugs(company):
        for kind in ("greenhouse", "lever", "ashby"):
            if kind == "greenhouse":
                url = f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=false"
            elif kind == "lever":
                url = f"https://api.lever.co/v0/postings/{slug}?mode=json"
            else:
                url = f"https://api.ashbyhq.com/posting-api/job-board/{slug}"
            if url not in cache:
                await _sleep(delay)
            data = await asyncio.to_thread(_json, url, cache)
            if not data:
                continue
            if kind == "greenhouse":
                jobs = data.get("jobs", []) if isinstance(data, dict) else []
                names = {_norm_company(j.get("company_name") or "") for j in jobs if j.get("company_name")}
                if names and names != {_norm_company(company)}:
                    continue  # başka şirketin panosu
                rows = [(j.get("title"), j.get("absolute_url")) for j in jobs]
            elif kind == "lever":
                rows = [(j.get("text"), j.get("hostedUrl")) for j in data] if isinstance(data, list) else []
            else:
                rows = [(j.get("title"), j.get("jobUrl") or j.get("applyUrl"))
                        for j in data.get("jobs", [])] if isinstance(data, dict) else []
            hits = [(t, u) for t, u in rows if u and _norm_title(t) == want]
            if len(hits) == 1:
                return {"url": hits[0][1], "board_title": hits[0][0], "board": f"{kind}:{slug}"}
            if len(hits) > 1:
                return None  # belirsiz: tahmin etme
    return None


# --- Birleşik çözüm ---------------------------------------------------------------------

async def resolve_detailed(job, *, delay: float = DEFAULT_DELAY, cache: dict | None = None) -> dict | None:
    """{"url", "source": page|board_match|text_link, "board_title"?, "board"?} ya da None."""
    cache = {} if cache is None else cache
    site = site_of(job.url)
    if site is None:
        return None
    if is_resolved(job.apply_url):
        return {"url": job.apply_url, "source": getattr(job, "apply_url_source", "") or "page"}
    page_key = "page:" + job.url
    if page_key not in cache:
        await _sleep(delay)
        body = await asyncio.to_thread(fetch, job.url)
        cache[page_key] = body.decode("utf-8", "replace") if body else ""
    page = cache[page_key]
    found = apply_link_from_page(page, site, job.url) if page else None
    if found:
        return {"url": found, "source": "page"}
    if site in ("wwr", "remoteok"):
        m = await board_lookup(job.company, job.title, cache, delay)
        if m:
            return {**m, "source": "board_match"}
    link = ats_link_from_text(job.description)
    return {"url": link, "source": "text_link"} if link else None


async def resolve_apply_url(job, *, delay: float = DEFAULT_DELAY, cache: dict | None = None) -> str | None:
    r = await resolve_detailed(job, delay=delay, cache=cache)
    return r["url"] if r else None


async def resolve_many(jobs: list, *, delay: float = DEFAULT_DELAY, cap: int = PER_RUN_CAP) -> dict[str, dict]:
    """{job_id: sonuç sözlüğü}; yalnız çözülenler. En çok `cap` ilan denenir."""
    out, cache = {}, {}
    for job in [j for j in jobs if eligible(j)][:cap]:
        try:
            r = await resolve_detailed(job, delay=delay, cache=cache)
        except Exception:  # noqa: BLE001
            log.exception("Başvuru adresi çözülemedi: %s", job.id)
            continue
        if r and is_resolved(r["url"]):
            out[job.id] = r
    return out
