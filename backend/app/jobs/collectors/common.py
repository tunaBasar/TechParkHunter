"""Girişli tarayıcı toplayıcıları için ortak parçalar.

Tasarım: her site için iki saf (ağsız) ayrıştırıcı vardır:
`parse_listing(html, src) -> list[JobPosting]` ve
`parse_detail(html, job) -> JobPosting`. Tarayıcı akışı (`run_browser_source`)
yalnızca sayfaları getirir, yavaş ve az sayıda istekle. Toplayıcı hiçbir
zaman giriş yapmaz: oturum yoksa `NeedsLogin` fırlatır.
"""

from __future__ import annotations

import html as html_lib
import json
from contextvars import ContextVar
import re
from dataclasses import dataclass
from typing import Callable
from urllib.parse import quote_plus

from app.automation.browser import (
    browser_session, human_pause, human_scroll, is_login_wall, session_state,
)
from app.jobs.htmlq import Node, parse_html
from app.jobs.models import ApplyType, JobPosting
from app.utils.logger import get_logger

logger = get_logger(__name__)

DEFAULT_MAX_PAGES = 2       # sorgu başına en çok sayfa
DEFAULT_MAX_DETAILS = 15    # kaynak başına en çok ilan detayı
DEFAULT_MAX_QUERIES = 6     # sorgu x konum kombinasyonu üst sınırı
RECENT_MAX_PAGES = 1        # son arama 24 saatten yeniyse sorgu başına yalnız ilk sayfa
IDLE_WAIT_MS = 4000         # sayfa yüklendikten sonra ağ sessizliği için en çok bekleme

# collect_all kaynak başına bir sözlük verir; toplayıcı bulduğu ilanları buraya da yazar.
# Kaynak süre bütçesi aşılıp görev iptal edilince o ana kadarki ilanlar buradan alınır.
partial_sink: ContextVar[dict | None] = ContextVar("partial_sink", default=None)


class NeedsLogin(Exception):
    """Oturum yok: kullanıcı `scripts.browser_login` ile giriş yapmalı."""


class SourceBlocked(Exception):
    """Site otomasyonu engelledi (captcha / erişim reddi). Atlatılmaya çalışılmaz."""


BLOCK_MARKERS = (
    "px-captcha", "access to this page has been denied", "i̇stek engellendi", "istek engellendi",
    "blocked - indeed", "request rejected", "just a moment", "cf-challenge", "robot olmadığınızı",
    "unusual traffic",
)


def block_reason(html: str) -> str | None:
    head = (html or "")[:20000].lower()
    for m in BLOCK_MARKERS:
        if m in head:
            return m
    return None


def clean(s: str) -> str:
    return re.sub(r"\s+", " ", html_lib.unescape(s or "")).strip()


def queries_and_locations(src: dict) -> list[tuple[str, str]]:
    """Kaynak ayarlarından (sorgu, konum) çiftleri. Hiçbir tercih koda gömülü değildir."""
    queries = [q for q in src.get("queries", []) if q and q.strip()]
    locs = src.get("locations")
    if not locs:
        locs = [src["location"]] if src.get("location") else [""]
    pairs = [(q, loc) for q in queries for loc in locs]
    return pairs[: int(src.get("max_queries", DEFAULT_MAX_QUERIES))]


def plan_levels(src: dict) -> list[str]:
    """Seviye (intern/entry/junior): kaynak ayarı, yoksa kullanıcının arama planı. Koda gömülü değil."""
    levels = src.get("levels")
    if levels is None:
        try:
            from app.jobs.search_plan import get_plan
            levels = get_plan().get("levels") or []
        except Exception:  # noqa: BLE001  ayar deposu yoksa (test, betik) seviye süzgeci yok
            levels = []
    return [str(lv) for lv in levels]


def level_paths(src: dict, mapping: dict[str, str]) -> list[str]:
    """Plan seviyelerinin sitedeki liste yolları; seviye yoksa sitenin tüm junior listeleri."""
    paths = [mapping[lv] for lv in plan_levels(src) if lv in mapping]
    return list(dict.fromkeys(paths or mapping.values()))


def q(s: str) -> str:
    return quote_plus(s or "")


def ldjson_jobposting(root: Node) -> dict:
    """Sayfadaki schema.org JobPosting JSON-LD'sini döner (yoksa {})."""
    for s in root.find_all("script", type="application/ld+json"):
        raw = "".join(c.data for c in s.children)
        try:
            # strict=False: bazı siteler açıklamada ham satır sonu bırakıyor (Toptalent).
            data = json.loads(raw, strict=False)
        except ValueError:
            continue
        items = data if isinstance(data, list) else data.get("@graph", [data]) if isinstance(data, dict) else []
        for item in items:
            if isinstance(item, dict) and item.get("@type") == "JobPosting":
                return item
    return {}


def ld_location(ld: dict) -> str:
    loc = ld.get("jobLocation")
    locs = loc if isinstance(loc, list) else [loc] if loc else []
    names = []
    for l in locs[:3]:
        addr = (l or {}).get("address") or {}
        part = ", ".join(x for x in (addr.get("addressLocality"), addr.get("addressRegion"),
                                     addr.get("addressCountry")) if x and x not in ("null",))
        if part and part not in names:
            names.append(part)
    return " | ".join(names)


def apply_ld(job: JobPosting, ld: dict) -> JobPosting:
    """JSON-LD'den açıklama, tarih, konum ve maaş bilgisini ilana işler."""
    from app.jobs.sources import html_to_text

    if not ld:
        return job
    upd: dict = {}
    desc = html_to_text(html_lib.unescape(ld.get("description") or ""))
    if desc:
        upd["description"] = desc
    if ld.get("datePosted") and not job.posted_at:
        upd["posted_at"] = str(ld["datePosted"])
    loc = ld_location(ld)
    if loc and not job.location:
        upd["location"] = loc
    if ld.get("jobLocationType") == "TELECOMMUTE":
        upd["remote"] = True
    org = (ld.get("hiringOrganization") or {}).get("name")
    if org and not job.company:
        upd["company"] = clean(org)
    return job.model_copy(update=upd)


def domain_of(url: str) -> str:
    m = re.match(r"https?://([^/]+)", url or "")
    return (m.group(1).lower() if m else "")


# --- Tarayıcı akışı ---

@dataclass
class SiteSpec:
    site: str                                   # oturum anahtarı (linkedin, indeed, ...)
    parse_listing: Callable[[str, dict], list[JobPosting]]
    parse_detail: Callable[[str, JobPosting], JobPosting]
    build_url: Callable[[dict, str, str, int], str]   # (src, query, location, page) -> url
    require_login: bool = True


async def _goto(page, url: str) -> str:
    await page.goto(url, wait_until="domcontentloaded", timeout=30000)
    try:
        await page.wait_for_load_state("networkidle", timeout=IDLE_WAIT_MS)
    except Exception:
        pass
    html = await page.content()
    why = block_reason(html)
    if why:
        raise SourceBlocked(f"Site erişimi engelledi ({why}). Otomasyon durduruldu.")
    return html


async def run_browser_source(src: dict, cfg: dict, spec: SiteSpec) -> list[JobPosting]:
    from app.jobs.sources import title_allowed

    site_state = session_state(spec.site)
    required = bool(src.get("require_login", spec.require_login))
    if required and site_state == "logged_out":
        raise NeedsLogin(f"{src.get('name', spec.site)} için oturum yok. "
                         f"Önce: uv run python -m scripts.browser_login {spec.site}")
    max_pages = int(src.get("max_pages", DEFAULT_MAX_PAGES))
    if src.get("_recent"):
        max_pages = min(max_pages, RECENT_MAX_PAGES)
    max_details = int(src.get("max_details", DEFAULT_MAX_DETAILS))
    skip_detail = src.get("_skip_detail") or set()  # açıklaması kayıtlı bilinen ilanlar (job.id)
    sink = partial_sink.get()
    found: dict[str, JobPosting] = sink if sink is not None else {}

    async with browser_session(headless=None) as context:
        page = await context.new_page()
        for query, location in queries_and_locations(src):
            for pageno in range(max_pages):
                html = await _goto(page, spec.build_url(src, query, location, pageno))
                if required and await is_login_wall(page):
                    raise NeedsLogin(f"{src.get('name', spec.site)} giriş istiyor; oturum süresi dolmuş olabilir.")
                await human_scroll(page, steps=3)
                html = await page.content()
                cards = spec.parse_listing(html, src)
                new = [c for c in cards if c.external_id not in found]
                for c in new:
                    found[c.external_id] = c
                if not cards:
                    break
                await human_pause(2.0, 4.0)
        jobs = [j for j in found.values() if title_allowed(j.title, cfg)]
        need = [i for i, j in enumerate(jobs) if j.id not in skip_detail][:max_details]
        for i in need:
            job = jobs[i]
            try:
                html = await _goto(page, job.url)
                jobs[i] = found[job.external_id] = spec.parse_detail(html, job)
            except SourceBlocked:
                raise
            except Exception as exc:  # tek ilan hatası akışı bozmaz
                logger.warning(f"{spec.site} detay alınamadı ({job.url}): {exc}")
            if i != need[-1]:
                await human_pause(2.0, 4.5)
        await page.close()
    return jobs
