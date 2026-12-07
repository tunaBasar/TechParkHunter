"""Site yapısını bilmeden bir teknoparkın firma listesini içe aktarır.

YAML/selector yazmadan çalışır: liste sayfasındaki, adresinde --detail-pattern
geçen tüm linkleri firma detay sayfası sayar; sayfalama linklerini (Sonraki,
», ?page=N, /page/N) takip eder; her detay sayfasından firma adı, e-posta ve
web sitesini çıkarır. Web sitesi ve e-posta yalnızca alan adı firma adıyla
eşleşiyorsa kabul edilir (teknoparkın kendi adresi ya da footer linkleri
yanlışlıkla firmaya yazılmasın diye).

Mevcut kayıtların başvuru durumuna dokunmaz (INSERT OR IGNORE).

Kullanım (backend klasöründe):
    uv run python -m scripts.import_park \
        --slug teknopark_izmir --name "Teknopark İzmir (İYTE)" \
        --list-url https://teknoparkizmir.com.tr/tr/firma-listesi/ \
        --detail-pattern /firma-listesi/
    (önce --dry-run ile ilk 10 firmayı görmek için deneyebilirsin)
"""

import argparse
import asyncio
import json
import re
import sqlite3
import unicodedata
from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse

from playwright.async_api import async_playwright

from app.storage.json_store import JsonStore
from app.storage.models import Company, ScrapedData
from scripts.common import COMPANIES_DIR, DB_PATH

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")
SOCIAL = ("facebook.", "twitter.", "x.com", "instagram.", "linkedin.", "youtube.",
          "google.", "wa.me", "whatsapp", "themeforest", "wordpress.", "apple.com",
          "goo.gl", "t.me", "tiktok", "gov.tr", "edu.tr")
LEGAL = {"A", "S", "AS", "LTD", "STI", "ANONIM", "LIMITED", "SIRKETI", "SAN", "TIC",
         "VE", "SANAYI", "TICARET", "YAZILIM", "BILISIM", "TEKNOLOJI", "TEKNOLOJILERI",
         "ARGE", "AR", "GE", "DANISMANLIK", "MUHENDISLIK", "HIZMETLERI", "INC", "LLC"}


def fold(s: str) -> str:
    s = s.replace("ı", "i").replace("İ", "I")
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()


def slugify(s: str) -> str:
    return re.sub(r"_+", "_", re.sub(r"[^a-z0-9]+", "_", fold(s).lower())).strip("_")


def tokens(name: str) -> list[str]:
    out = []
    for w in re.split(r"[^A-Za-z0-9]+", fold(name).upper()):
        if len(w) >= 4 and w not in LEGAL:
            out.append(w.lower())
    return out


def domain_matches(host: str, name: str) -> bool:
    host = host.lower().replace("www.", "").replace("-", "")
    return any(t in host for t in tokens(name)[:3])


async def collect_detail_links(page, list_url: str, pattern: str, max_pages: int) -> dict[str, str]:
    links: dict[str, str] = {}
    visited: set[str] = set()
    queue = [list_url]
    while queue and len(visited) < max_pages:
        url = queue.pop(0)
        if url in visited:
            continue
        visited.add(url)
        try:
            resp = await page.goto(url, wait_until="networkidle", timeout=30000)
        except Exception as exc:
            print(f"  ! {url}: {exc.__class__.__name__}")
            continue
        # Lazy-load / "daha fazla" listeleri için sayfayı aşağı kaydır.
        for _ in range(8):
            await page.mouse.wheel(0, 4000)
            await page.wait_for_timeout(400)
        anchors = await page.eval_on_selector_all(
            "a[href]", "els => els.map(e => [e.href, (e.innerText||e.title||'').trim()])")
        if len(visited) == 1:
            title = await page.title()
            status = resp.status if resp else "?"
            print(f"  🔎 {url} → HTTP {status}, başlık: {title!r}, {len(anchors)} link")
            for href, text in anchors[:200]:
                if pattern in href or len(anchors) < 40:
                    print(f"     {text[:40]!r} → {href}")
        for href, text in anchors:
            clean = href.split("#")[0]
            path = urlparse(clean).path.rstrip("/")
            if pattern in clean and path != urlparse(list_url).path.rstrip("/"):
                if clean not in links or (text and len(text) > len(links[clean])):
                    links[clean] = text
            low = (text or "").lower()
            is_pager = (re.search(r"[?&](page|sayfa|p)=\d+", clean) or re.search(r"/page/\d+", clean)
                        or low in {"sonraki", "next", "»", "›", ">"})
            if is_pager and urlparse(clean).netloc == urlparse(list_url).netloc and clean not in visited:
                queue.append(clean)
    return links


async def read_detail(context, url: str, fallback_name: str, park_host: str) -> Company | None:
    page = await context.new_page()
    try:
        await page.goto(url, wait_until="domcontentloaded", timeout=30000)
        await page.wait_for_timeout(800)
        name = fallback_name
        for sel in ("h1", "h2"):
            el = await page.query_selector(sel)
            if el:
                t = (await el.inner_text()).strip()
                if 3 <= len(t) <= 160:
                    name = t
                    break
        if not name:
            return None
        hrefs = await page.eval_on_selector_all("a[href]", "els => els.map(e => e.href)")
        text = await page.inner_text("body")

        website = None
        for h in hrefs:
            host = urlparse(h).netloc.lower()
            if (h.startswith("http") and host and park_host not in host
                    and not any(s in host for s in SOCIAL) and domain_matches(host, name)):
                website = f"{urlparse(h).scheme}://{host}"
                break

        emails = [h[7:].split("?")[0] for h in hrefs if h.startswith("mailto:")]
        emails += EMAIL_RE.findall(text or "")
        email = None
        for e in emails:
            dom = e.split("@")[-1].lower()
            if park_host in dom:
                continue
            if (website and dom.replace("www.", "") in website) or domain_matches(dom, name):
                email = e.strip().lower()
                break

        return Company(id="", name=name, website=website, contact_email=email, detail_url=url)
    except Exception:
        return None
    finally:
        await page.close()


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--slug", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--list-url", required=True)
    ap.add_argument("--detail-pattern", required=True)
    ap.add_argument("--max-pages", type=int, default=40)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    park_host = urlparse(args.list_url).netloc.lower().replace("www.", "")
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(user_agent=UA)
        page = await context.new_page()
        links = await collect_detail_links(page, args.list_url, args.detail_pattern, args.max_pages)
        print(f"🔗 {len(links)} firma sayfası bulundu.")
        items = list(links.items())[: 10 if args.dry_run else None]

        sem = asyncio.Semaphore(4)

        async def one(u, t):
            async with sem:
                return await read_detail(context, u, t, park_host)

        companies = [c for c in await asyncio.gather(*(one(u, t) for u, t in items)) if c]
        await browser.close()

    for c in companies:
        c.id = f"{args.slug}_{slugify(c.name)}"
        c.source, c.source_name = args.slug, args.name
    print(f"🏢 {len(companies)} firma okundu; "
          f"{sum(1 for c in companies if c.website)} web sitesi, "
          f"{sum(1 for c in companies if c.contact_email)} e-posta.")
    if args.dry_run:
        for c in companies:
            print(f"  - {c.name} | {c.website or '-'} | {c.contact_email or '-'}")
        return

    now = datetime.now(timezone.utc)
    store = JsonStore(str(COMPANIES_DIR))
    existing = store.load_scraped_data(args.slug)
    known = {c.id for c in existing.companies} if existing else set()
    merged = (existing.companies if existing else []) + [c for c in companies if c.id not in known]
    store.save_scraped_data(ScrapedData(source=args.slug, source_name=args.name, scraped_at=now,
                                        total_companies=len(merged), companies=merged))

    conn = sqlite3.connect(DB_PATH)
    added = 0
    for c in companies:
        cur = conn.execute(
            """INSERT OR IGNORE INTO companies (id, name, source, source_name, sector, sector_tags,
               description, website, contact_email, detail_url, application_status, notes,
               scraped_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?, 'not_applied', '', ?, ?)""",
            (c.id, c.name, c.source, c.source_name, c.sector, json.dumps(c.sector_tags),
             c.description, c.website, c.contact_email, c.detail_url, now.isoformat(), now.isoformat()))
        added += cur.rowcount
    conn.commit()
    print(f"✅ {added} yeni firma veritabanına eklendi (mevcutlara dokunulmadı).")


if __name__ == "__main__":
    asyncio.run(main())
