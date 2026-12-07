"""Henüz başvurulmamış ve e-postası olmayan şirketlerin web sitesinden
iletişim e-postasını bulur (Playwright, app/scraping/contact_finder.py).

Kullanım (backend klasöründe):
    uv run python -m scripts.find_emails                 # tüm uygun şirketler
    uv run python -m scripts.find_emails --sources depark teknopark_ankara
    uv run python -m scripts.find_emails --websites-file data/depark_websites.json
    uv run python -m scripts.find_emails --all-sectors    # yazılım filtresini kapat

--websites-file: {"<şirket id>": "https://site.com", ...} biçiminde bir JSON.
Önce bu web sitelerini kayda yazar, sonra e-posta arar (Depark kayıtlarında
web sitesi bilgisi olmadığı için gerekli).
"""

import argparse
import asyncio
import csv
import json
from datetime import datetime
from pathlib import Path

from app.scraping.contact_finder import find_contact_email
from scripts.relevance import classify
from scripts.common import (
    EXCLUDED_SOURCES,
    OUTBOX_DIR,
    db_connect,
    has_website,
    is_software_company,
    load_companies,
    update_company,
)

CONCURRENCY = 3


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sources", nargs="*", help="Sadece bu teknopark slug'ları")
    ap.add_argument("--websites-file", help="{id: website} JSON dosyası")
    ap.add_argument("--all-sectors", action="store_true", help="İlgi filtresini kapat")
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    conn = db_connect()
    companies = load_companies(conn)
    by_id = {c["id"]: c for c in companies}

    if args.websites_file:
        mapping = json.loads(Path(args.websites_file).read_text(encoding="utf-8"))
        n = 0
        for cid, url in mapping.items():
            c = by_id.get(cid)
            if c and url and not has_website(c):
                update_company(conn, c, {"website": url})
                c["website"] = url
                n += 1
        print(f"✔ {n} şirkete web sitesi yazıldı.")

    targets = [
        c for c in companies
        if c.get("application_status") == "not_applied"
        and not c.get("contact_email")
        and has_website(c)
        and c.get("source") not in EXCLUDED_SOURCES
        and (not args.sources or c.get("source") in args.sources)
    ]
    if not args.all_sectors:
        rel = classify(targets)
        skipped = [c for c in targets if not rel[c["id"]]["relevant"]]
        targets = [c for c in targets if rel[c["id"]]["relevant"]]
        print(f"🎯 İlgi filtresi: {len(targets)} ilgili, {len(skipped)} ilgisiz şirket elendi.")
    if args.limit:
        targets = targets[: args.limit]
    print(f"🔎 {len(targets)} şirketin web sitesinde e-posta aranacak...")

    sem = asyncio.Semaphore(CONCURRENCY)
    results: list[tuple[dict, str | None]] = []

    async def worker(c: dict) -> None:
        async with sem:
            try:
                email = await asyncio.wait_for(find_contact_email(c["website"]), timeout=120)
            except Exception as exc:  # zaman aşımı, DNS vb.
                print(f"  ✗ {c['name'][:50]}: {exc.__class__.__name__}")
                email = None
            results.append((c, email))
            if email:
                update_company(conn, c, {"contact_email": email})
                print(f"  ✓ {c['name'][:50]} → {email}")

    await asyncio.gather(*(worker(c) for c in targets))

    OUTBOX_DIR.mkdir(parents=True, exist_ok=True)
    out = OUTBOX_DIR / f"find_emails_{datetime.now():%Y%m%d_%H%M}.csv"
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "source", "name", "website", "email"])
        for c, email in results:
            w.writerow([c["id"], c["source"], c["name"], c["website"], email or ""])
    found = sum(1 for _, e in results if e)
    print(f"\n✅ {found}/{len(results)} şirkette e-posta bulundu. Rapor: {out}")


if __name__ == "__main__":
    asyncio.run(main())
