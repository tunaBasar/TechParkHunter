"""Site yapısını bilmeden bir teknoparkın firma listesini okur (scripts/import_park'tan taşındı).

Liste sayfasındaki, adresinde `detail_pattern` geçen linkler firma detay sayfası sayılır;
sayfalama linkleri (Sonraki, », ?page=N, /page/N) izlenir; her detay sayfasından firma adı,
e-posta, web sitesi ve faaliyet metni çıkarılır. Web sitesi ve e-posta yalnızca alan adı firma
adıyla eşleşiyorsa kabul edilir. `detail_pattern` verilmezse liste sayfasındaki linklerden
tahmin edilir.

Tarayıcı erişimi `Reader` üzerinden yapılır; testler sahte okuyucu verir (ağa çıkılmaz).
"""

from __future__ import annotations

import asyncio
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Awaitable, Callable, Protocol
from urllib.parse import urlparse

from app.campaign.textutil import EMAIL_RE, SOCIAL, domain_matches, slugify

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
DESCRIPTION_LABELS = ("faaliyet alan", "faaliyet konu", "faaliyetler", "uzmanlık alan", "sektör",
                      "hakkında", "hakkımızda", "about", "ürün", "hizmet", "çalışma alan")
DESCRIPTION_MAX = 1500


@dataclass
class ListPage:
    anchors: list[tuple[str, str]]
    title: str = ""
    status: int | None = None


@dataclass
class DetailPage:
    headings: list[str]
    hrefs: list[str]
    text: str


@dataclass
class Firm:
    name: str
    detail_url: str
    website: str | None = None
    email: str | None = None
    description: str = ""
    lines: list[str] = field(default_factory=list, repr=False)

    def public(self) -> dict:
        return {"name": self.name, "website": self.website, "email": self.email, "detail_url": self.detail_url}


class Reader(Protocol):
    async def list_page(self, url: str) -> ListPage | None: ...
    async def detail_page(self, url: str) -> DetailPage | None: ...


Progress = Callable[[int, int], None]


def is_pager(href: str, text: str) -> bool:
    low = (text or "").strip().lower()
    return bool(re.search(r"[?&](page|sayfa|p)=\d+", href) or re.search(r"/page/\d+", href)
                or low in {"sonraki", "next", "»", "›", ">"})


def infer_detail_pattern(list_url: str, anchors: list[tuple[str, str]]) -> str | None:
    """Aynı sitede, liste adresinden derin ve en sık görülen yol önekini (en az 3 link) seçer."""
    base = urlparse(list_url)
    list_path = base.path.rstrip("/")
    counts: Counter[str] = Counter()
    for href, text in anchors:
        u = urlparse(href.split("#")[0])
        if u.netloc and u.netloc != base.netloc:
            continue
        path = u.path.rstrip("/")
        if not path or path == list_path or is_pager(href, text):
            continue
        parts = [p for p in path.split("/") if p]
        if len(parts) < 2:
            continue
        counts["/" + "/".join(parts[:-1]) + "/"] += 1
    if not counts:
        return None
    prefix, n = counts.most_common(1)[0]
    return prefix if n >= 3 else None


def detail_links(list_url: str, pattern: str, anchors: list[tuple[str, str]]) -> dict[str, str]:
    links: dict[str, str] = {}
    list_path = urlparse(list_url).path.rstrip("/")
    for href, text in anchors:
        clean = href.split("#")[0]
        if pattern in clean and urlparse(clean).path.rstrip("/") != list_path and not is_pager(clean, text):
            if clean not in links or (text and len(text) > len(links[clean])):
                links[clean] = (text or "").strip()
    return links


def pager_links(list_url: str, anchors: list[tuple[str, str]]) -> list[str]:
    host = urlparse(list_url).netloc
    return [h.split("#")[0] for h, t in anchors if is_pager(h, t) and urlparse(h).netloc == host]


def _description(lines: list[str]) -> str:
    """Faaliyet alanı / hakkında bölümünü, yoksa bütün özgün satırları döndürür."""
    for i, ln in enumerate(lines):
        low = ln.lower()
        if any(lbl in low for lbl in DESCRIPTION_LABELS) and len(ln) < 60:
            part = " ".join(lines[i + 1:i + 8]).strip()
            if part:
                return part[:DESCRIPTION_MAX]
    return " ".join(lines)[:DESCRIPTION_MAX]


def parse_detail(page: DetailPage, url: str, fallback_name: str, park_host: str) -> Firm | None:
    name = fallback_name
    for t in page.headings:
        t = (t or "").strip()
        if 3 <= len(t) <= 160:
            name = t
            break
    if not name:
        return None
    website = None
    for h in page.hrefs:
        host = urlparse(h).netloc.lower()
        if (h.startswith("http") and host and park_host not in host
                and not any(s in host for s in SOCIAL) and domain_matches(host, name)):
            website = f"{urlparse(h).scheme}://{host}"
            break
    emails = [h[7:].split("?")[0] for h in page.hrefs if h.startswith("mailto:")]
    emails += EMAIL_RE.findall(page.text or "")
    email = None
    for e in emails:
        dom = e.split("@")[-1].lower()
        if park_host in dom:
            continue
        if (website and dom.replace("www.", "") in website) or domain_matches(dom, name):
            email = e.strip().lower()
            break
    lines = [ln.strip() for ln in (page.text or "").splitlines() if len(ln.strip()) >= 3]
    return Firm(name=name, detail_url=url, website=website, email=email, lines=lines)


def strip_boilerplate(firms: list[Firm]) -> None:
    """Çoğu detay sayfasında tekrar eden satırlar (menü, alt bilgi) açıklamaya girmez;
    yoksa park sitesinin menüsündeki kelimeler her firmayı "ilgili" gösterir."""
    if len(firms) >= 3:
        freq = Counter(ln for f in firms for ln in set(f.lines))
        common = {ln for ln, n in freq.items() if n >= max(2, len(firms) // 2)}
    else:
        common = set()
    for f in firms:
        own = [ln for ln in f.lines if ln not in common and ln != f.name]
        f.description = _description(own)


async def collect(reader: Reader, list_url: str, detail_pattern: str | None = None, *,
                  max_pages: int = 40, limit: int | None = None, concurrency: int = 4,
                  on_progress: Progress | None = None,
                  cancelled: Callable[[], bool] = lambda: False) -> tuple[str | None, list[Firm]]:
    """(kullanılan detay deseni, firmalar). `limit` önizleme içindir."""
    links: dict[str, str] = {}
    visited: set[str] = set()
    queue = [list_url]
    pattern = detail_pattern
    while queue and len(visited) < max_pages and not cancelled():
        url = queue.pop(0)
        if url in visited:
            continue
        visited.add(url)
        page = await reader.list_page(url)
        if page is None:
            continue
        if not pattern:
            pattern = infer_detail_pattern(list_url, page.anchors)
            if not pattern:
                return None, []
        for k, v in detail_links(list_url, pattern, page.anchors).items():
            if k not in links or len(v) > len(links[k]):
                links[k] = v
        queue += [u for u in pager_links(list_url, page.anchors) if u not in visited]
        if limit and len(links) >= limit:
            break
    items = list(links.items())[:limit] if limit else list(links.items())
    park_host = urlparse(list_url).netloc.lower().replace("www.", "")
    sem = asyncio.Semaphore(concurrency)
    done = 0
    total = len(items)

    async def one(u: str, t: str) -> Firm | None:
        nonlocal done
        async with sem:
            if cancelled():
                return None
            page = await reader.detail_page(u)
            done += 1
            if on_progress:
                on_progress(done, total)
            return parse_detail(page, u, t, park_host) if page else None

    firms = [f for f in await asyncio.gather(*(one(u, t) for u, t in items)) if f]
    strip_boilerplate(firms)
    return pattern, firms


def company_id(slug: str, name: str) -> str:
    return f"{slug}_{slugify(name)}"


# ---- Playwright okuyucu (gerçek kullanım) ----

class PlaywrightReader:
    def __init__(self, context):
        self.context = context

    async def list_page(self, url: str) -> ListPage | None:
        page = await self.context.new_page()
        try:
            resp = await page.goto(url, wait_until="networkidle", timeout=30000)
            for _ in range(8):  # lazy-load / "daha fazla" listeleri
                await page.mouse.wheel(0, 4000)
                await page.wait_for_timeout(400)
            anchors = await page.eval_on_selector_all(
                "a[href]", "els => els.map(e => [e.href, (e.innerText||e.title||'').trim()])")
            return ListPage([tuple(a) for a in anchors], await page.title(), resp.status if resp else None)
        except Exception:
            return None
        finally:
            await page.close()

    async def detail_page(self, url: str) -> DetailPage | None:
        page = await self.context.new_page()
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=30000)
            await page.wait_for_timeout(800)
            heads = []
            for sel in ("h1", "h2"):
                el = await page.query_selector(sel)
                if el:
                    heads.append((await el.inner_text()).strip())
            hrefs = await page.eval_on_selector_all("a[href]", "els => els.map(e => e.href)")
            return DetailPage(heads, hrefs, await page.inner_text("body"))
        except Exception:
            return None
        finally:
            await page.close()


async def with_playwright(fn: Callable[[Reader], Awaitable]):
    from playwright.async_api import async_playwright

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        try:
            context = await browser.new_context(user_agent=UA)
            return await fn(PlaywrightReader(context))
        finally:
            await browser.close()
