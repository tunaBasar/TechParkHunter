"""ODTÜ Teknokent (Ankara) firma rehberini içe aktarır.

Kaynak: https://www.odtuteknokent.com.tr/tr/firmalar/tum-firmalar.php sayfası,
verisini /assets/data/companies.json dosyasından okur (23.11.2026: 392 firma,
her kayıtta yalnızca "name" ve "url"). Sektör bilgisi yok; e-postayı sonra
find_emails bulur. Web sitesi teknoparkın kendi dosyasından gelir, tahmin değildir.

Neden: ODTÜ Teknokent, Teknokent Savunma Sanayii Kümelenmesi'nin (TSSK) merkezi.
Ankara'da yerinde çalışma yalnızca savunma/havacılık firmaları için düşünülüyor;
diğer firmalara e-posta şablonu zaten "uzaktan" cümlesini koyar.

Tekrar e-posta atmamak için: web sitesi alan adı (domain) ya da sadeleştirilmiş adı
veritabanında başka bir kaynakta zaten kayıtlı olan firmalar ATLANIR.

Kullanım (backend klasöründe):
    uv run python -m scripts.import_odtu_teknokent --dry-run             # sadece listeler
    uv run python -m scripts.import_odtu_teknokent --defense-only --dry-run
    uv run python -m scripts.import_odtu_teknokent [--defense-only]      # veritabanına yazar
"""

import argparse
import json
import re
import sqlite3
import urllib.request
from datetime import datetime, timezone
from urllib.parse import urlparse

from app.storage.json_store import JsonStore
from app.storage.models import Company, ScrapedData
from scripts.common import COMPANIES_DIR, DB_PATH
from scripts.import_park import UA, fold, slugify

SLUG = "odtu_teknokent"
PARK_NAME = "ODTÜ Teknokent"
JSON_URL = "https://www.odtuteknokent.com.tr/assets/data/companies.json"
DETAIL_URL = "https://www.odtuteknokent.com.tr/tr/firmalar/tum-firmalar.php"
DEFENSE_RE = re.compile(r"SAVUNMA|HAVACILIK|UZAY|DEFEN[CS]E|AERO|AVIATION|AVIYONIK|RADAR|SILAH|MUHIMMAT|FUZE", re.I)
LEGAL = {"A", "S", "AS", "LTD", "STI", "ANONIM", "LIMITED", "SIRKETI", "SAN", "TIC", "VE",
         "SANAYI", "TICARET", "SIRKET", "INC", "LLC"}


def domain(url: str | None) -> str | None:
    if not url:
        return None
    if not url.startswith("http"):
        url = "https://" + url
    host = (urlparse(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host or None


GENERIC = {"YAZILIM", "BILISIM", "BILGI", "TEKNOLOJI", "TEKNOLOJILERI", "TEKNOLOJILER", "MUHENDISLIK",
           "DANISMANLIK", "ELEKTRONIK", "SISTEMLERI", "SISTEM", "BILGISAYAR", "ARGE", "AR", "GE", "SAVUNMA",
           "HAVACILIK", "UZAY", "ENERJI", "SAGLIK", "DIJITAL", "INOVASYON", "TEKNIK", "EGITIM", "HIZMETLERI"}


def core_name(name: str) -> str:
    """Firmayı tanıtan ilk iki ayırt edici kelime. İlk kelime genel bir kelimeyse ("YAZILIM" gibi)
    ya da 3 harften kısaysa eşleştirmede kullanılmaz (boş döner), yanlış eşleşme olmasın."""
    words = [w for w in re.split(r"[^A-Z0-9]+", fold(name).upper()) if w and w not in LEGAL]
    if not words or words[0] in GENERIC or len(words[0]) < 3:
        return ""
    return " ".join(words[:2])


def existing_index(conn: sqlite3.Connection, own_slug: str = SLUG) -> tuple[dict, dict]:
    by_dom, by_name = {}, {}
    for name, src, web, status in conn.execute(
            "SELECT name, source, website, application_status FROM companies WHERE source != ?", (own_slug,)):
        d = domain(web)
        if d:
            by_dom[d] = (name, src, status)
        key = core_name(name)
        if key:
            by_name.setdefault(key, (name, src, status))
    return by_dom, by_name


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--defense-only", action="store_true",
                    help="sadece adında savunma/havacılık/uzay geçen firmalar")
    args = ap.parse_args()

    req = urllib.request.Request(JSON_URL, headers={"User-Agent": UA})
    rows = json.load(urllib.request.urlopen(req, timeout=30))
    print(f"🔎 {JSON_URL} → {len(rows)} firma")
    if args.defense_only:
        rows = [r for r in rows if DEFENSE_RE.search(fold(r.get("name", "")))]
        print(f"🛡️  {len(rows)} tanesinin adında savunma/havacılık/uzay geçiyor")

    conn = sqlite3.connect(DB_PATH)
    by_dom, by_name = existing_index(conn)
    companies, skipped = [], []
    for r in rows:
        name = (r.get("name") or "").strip()
        web = (r.get("url") or "").strip().rstrip("/") or None
        if not name:
            continue
        hit = by_dom.get(domain(web)) if domain(web) else None
        hit = hit or (by_name.get(core_name(name)) if core_name(name) else None)
        if hit:
            skipped.append((name, hit))
            continue
        tags = ["savunma/havacılık"] if DEFENSE_RE.search(fold(name)) else []
        companies.append(Company(
            id=f"{SLUG}_{slugify(name)}", name=name, sector=tags[0] if tags else None, sector_tags=tags,
            description=None, website=web, detail_url=DETAIL_URL, source=SLUG, source_name=PARK_NAME,
        ))

    print(f"↷ {len(skipped)} firma başka bir teknopark kaydıyla eşleşti, atlandı (tekrar e-posta olmasın).")
    print(f"🏢 {len(companies)} yeni aday; {sum(1 for c in companies if c.sector_tags)} tanesi savunma/havacılık adlı.")
    if args.dry_run:
        for name, (oname, src, status) in skipped:
            print(f"  ↷ {name[:60]}  ==  {oname[:40]} [{src}, {status}]")
        for c in companies:
            print(f"  - {c.name} | {c.website or '-'}{' | SAVUNMA' if c.sector_tags else ''}")
        return

    now = datetime.now(timezone.utc)
    store = JsonStore(str(COMPANIES_DIR))
    existing = store.load_scraped_data(SLUG)
    known = {c.id for c in existing.companies} if existing else set()
    merged = (existing.companies if existing else []) + [c for c in companies if c.id not in known]
    store.save_scraped_data(ScrapedData(source=SLUG, source_name=PARK_NAME, scraped_at=now,
                                        total_companies=len(merged), companies=merged))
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
    main()
