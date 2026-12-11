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
import sqlite3
from datetime import datetime, timezone

from app.campaign import importer
from app.campaign.textutil import slugify
from app.storage.json_store import JsonStore
from app.storage.models import Company, ScrapedData
from scripts.common import COMPANIES_DIR, DB_PATH

# Liste/detay okuma mantığı app/campaign/importer.py'de (uygulamadaki "Teknokent ekle" de onu kullanır).


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--slug", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--list-url", required=True)
    ap.add_argument("--detail-pattern", required=True)
    ap.add_argument("--max-pages", type=int, default=40)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    async def run(reader):
        return await importer.collect(reader, args.list_url, args.detail_pattern,
                                      max_pages=args.max_pages, limit=10 if args.dry_run else None)

    _pattern, firms = await importer.with_playwright(run)
    companies = [Company(id="", name=f.name, website=f.website, contact_email=f.email,
                         detail_url=f.detail_url, description=f.description or None) for f in firms]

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
