"""data/companies/*.json dosyalarını veritabanıyla (techpark_hunter.db) eşitler.

Neden gerekli: eski scrape akışı JSON'u her seferinde sıfırdan yazıyordu ve aynı
şirket listede iki kez geçince JSON'da aynı id'li kopyalar oluşuyordu. Betikler
(send_batch, find_emails, log_reply) durumu DB'ye doğru yazdı ama JSON'da sadece
ilk kopyayı güncelledi. Sonuç: JSON ile DB arasında başvuru durumu farkları ve
sadece DB'de kalmış şirketler.

Bu betik:
1) JSON'daki tekrar eden id'leri tek kayda indirir,
2) application_status / notes / website / contact_email alanlarını DB'den alır
   (DB, betiklerin ve arayüzün yazdığı asıl kaynaktır),
3) DB'de olup JSON'da olmayan şirketleri JSON'a ekler.

Kullanım (backend klasöründe):
    uv run python -m scripts.sync_json_with_db           # sadece rapor
    uv run python -m scripts.sync_json_with_db --apply   # yedek alıp yazar
"""

import argparse
import shutil
from collections import defaultdict
from datetime import datetime, timezone

from app.storage.json_store import JsonStore
from app.storage.merge import dedupe_companies
from app.storage.models import ScrapedData
from scripts.common import COMPANIES_DIR, db_connect, load_companies, to_company

DB_FIELDS = ("application_status", "notes", "website", "contact_email")


def _norm(value):
    if value is None:
        return ""
    return getattr(value, "value", value)


def plan(store: JsonStore, db_rows: list[dict]) -> tuple[dict[str, ScrapedData], dict]:
    """Her kaynak için eşitlenmiş ScrapedData'yı ve bir değişiklik raporu döner."""
    rows_by_source: dict[str, dict[str, dict]] = defaultdict(dict)
    for row in db_rows:
        rows_by_source[row["source"]][row["id"]] = row

    sources = sorted(set(store.list_sources()) | set(rows_by_source))
    result: dict[str, ScrapedData] = {}
    report: dict[str, dict] = {}

    for source in sources:
        data = store.load_scraped_data(source)
        rows = rows_by_source.get(source, {})
        original = data.companies if data else []
        companies = dedupe_companies(original)
        stats = {"duplicates": len(original) - len(companies), "fields": 0, "added": 0,
                 "json_only": 0}

        for i, company in enumerate(companies):
            row = rows.get(company.id)
            if row is None:
                stats["json_only"] += 1
                continue
            updates = {f: row[f] for f in DB_FIELDS}
            updates["notes"] = updates["notes"] or ""
            changed = {f: v for f, v in updates.items()
                       if _norm(getattr(company, f)) != _norm(v)}
            if changed:
                stats["fields"] += 1
                # Modeli yeniden kur ki application_status enum olarak doğrulansın.
                companies[i] = type(company)(**{**company.model_dump(), **changed})

        known = {c.id for c in companies}
        for cid, row in rows.items():
            if cid not in known:
                companies.append(to_company(row))
                stats["added"] += 1

        if data is None:
            scraped_at = max((r.get("scraped_at") or "" for r in rows.values()), default="")
            data = ScrapedData(
                source=source,
                source_name=next(iter(rows.values())).get("source_name") or source,
                scraped_at=scraped_at or datetime.now(timezone.utc),
                total_companies=0,
                companies=[],
            )

        result[source] = data.model_copy(
            update={"companies": companies, "total_companies": len(companies)}
        )
        report[source] = stats

    return result, report


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="Yedek alıp JSON dosyalarını yaz")
    args = ap.parse_args()

    store = JsonStore(str(COMPANIES_DIR))
    conn = db_connect()
    synced, report = plan(store, load_companies(conn))

    total = {"duplicates": 0, "fields": 0, "added": 0, "json_only": 0}
    print(f"{'kaynak':<24} {'kopya':>6} {'alan farkı':>10} {'eklenecek':>9} {'sadece JSON':>11}")
    for source, stats in report.items():
        for k in total:
            total[k] += stats[k]
        if any(stats.values()):
            print(f"{source:<24} {stats['duplicates']:>6} {stats['fields']:>10} "
                  f"{stats['added']:>9} {stats['json_only']:>11}")
    print(f"{'TOPLAM':<24} {total['duplicates']:>6} {total['fields']:>10} "
          f"{total['added']:>9} {total['json_only']:>11}")

    if not any(total[k] for k in ("duplicates", "fields", "added")):
        print("✅ JSON ve DB zaten eşit.")
        return
    if not args.apply:
        print("ℹ️  Hiçbir şey yazılmadı. Yazmak için --apply ekleyin.")
        return

    backup = COMPANIES_DIR.parent / "backups" / f"{datetime.now():%Y%m%d_%H%M%S}_before_sync"
    shutil.copytree(COMPANIES_DIR, backup / "companies")
    for source, data in synced.items():
        if any(report[source][k] for k in ("duplicates", "fields", "added")):
            store.save_scraped_data(data)
    print(f"💾 JSON dosyaları güncellendi. Yedek: {backup}")


if __name__ == "__main__":
    main()
