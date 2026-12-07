"""Teknopark İzmir (İYTE) firma listesini içe aktarır.

Site 2026'da yenilendi: eski /tr/firma-listesi/ adresi 404 veriyor. Yeni
/tr/firmalar sayfasında 163 firmanın adı, sektörü, web sitesi ve açıklaması
kartların data-* özniteliklerinde duruyor (detay sayfası yok, e-posta yok).
Web sitesi teknoparkın kendi listesinden geldiği için tahmin değildir.

Mevcut kayıtların başvuru durumuna dokunmaz (INSERT OR IGNORE).

Kullanım (backend klasöründe):
    uv run python -m scripts.import_teknopark_izmir --dry-run   # sadece listeler
    uv run python -m scripts.import_teknopark_izmir             # veritabanına yazar
"""

import argparse
import asyncio
import json
import sqlite3
from datetime import datetime, timezone

from playwright.async_api import async_playwright

from app.storage.json_store import JsonStore
from app.storage.models import Company, ScrapedData
from scripts.common import COMPANIES_DIR, DB_PATH
from scripts.import_park import UA, slugify

SLUG = "teknopark_izmir"
PARK_NAME = "Teknopark İzmir (İYTE)"
LIST_URL = "https://www.teknoparkizmir.com.tr/tr/firmalar"

JS = """() => [...document.querySelectorAll('#companyGrid .tp-company-card')].map(c => ({
    name: (c.dataset.companyName || '').trim(),
    sector: (c.dataset.companySector || '').trim(),
    web: (c.dataset.companyWeb || '').trim(),
    about: (c.dataset.companyAbout || '').replace(/\\s+/g, ' ').trim(),
}))"""


def clean_web(url: str) -> str | None:
    url = (url or "").strip()
    if not url or url in {"#", "-", "http://", "https://"}:
        return None
    if not url.startswith("http"):
        url = "https://" + url
    return url.rstrip("/")


async def fetch_rows() -> list[dict]:
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await (await browser.new_context(user_agent=UA)).new_page()
        resp = await page.goto(LIST_URL, wait_until="networkidle", timeout=45000)
        rows = await page.evaluate(JS)
        print(f"🔎 {LIST_URL} → HTTP {resp.status if resp else '?'}, {len(rows)} firma kartı")
        await browser.close()
    return [r for r in rows if r["name"]]


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    rows = await fetch_rows()
    companies = []
    for r in rows:
        companies.append(Company(
            id=f"{SLUG}_{slugify(r['name'])}", name=r["name"],
            sector=r["sector"] or None, sector_tags=[r["sector"]] if r["sector"] else [],
            description=r["about"][:1000] or None, website=clean_web(r["web"]),
            detail_url=LIST_URL, source=SLUG, source_name=PARK_NAME,
        ))
    print(f"🏢 {len(companies)} firma; {sum(1 for c in companies if c.website)} web sitesi.")
    if args.dry_run:
        for c in companies:
            print(f"  - {c.name} | {c.sector or '-'} | {c.website or '-'}")
        return

    now = datetime.now(timezone.utc)
    store = JsonStore(str(COMPANIES_DIR))
    existing = store.load_scraped_data(SLUG)
    known = {c.id for c in existing.companies} if existing else set()
    merged = (existing.companies if existing else []) + [c for c in companies if c.id not in known]
    store.save_scraped_data(ScrapedData(source=SLUG, source_name=PARK_NAME, scraped_at=now,
                                        total_companies=len(merged), companies=merged))

    conn = sqlite3.connect(DB_PATH)
    added = 0
    for c in companies:
        cur = conn.execute(
            """INSERT OR IGNORE INTO companies (id, name, source, source_name, sector, sector_tags,
               description, website, contact_email, detail_url, application_status, notes,
               scraped_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?, 'not_applied', '', ?, ?)""",
            (c.id, c.name, c.source, c.source_name, c.sector, json.dumps(c.sector_tags, ensure_ascii=False),
             c.description, c.website, None, c.detail_url, now.isoformat(), now.isoformat()))
        added += cur.rowcount
    conn.commit()
    print(f"✅ {added} yeni firma veritabanına eklendi (mevcutlara dokunulmadı).")


if __name__ == "__main__":
    asyncio.run(main())
