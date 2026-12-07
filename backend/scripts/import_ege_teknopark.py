"""Ege Teknopark (Ege Üniversitesi, Bornova/İzmir) firma dizinini içe aktarır.

Kaynak: https://www.egeteknopark.com.tr/tr/firmalar (23.11.2026'da 144 yerleşik firma,
64'ü "Yazılım ve Dijital Teknolojiler"). Liste sayfası 12'şer kart gösterir ve
"Sonraki" düğmesiyle sayfalanır. Her kartta kategori ve firma adı (/tr/firmalar/<slug>
linki) var. Detay sayfasında resmî unvan, açıklama ve varsa "Web: <adres>" satırı
bulunur. Teknopark e-posta yayımlamıyor; e-postayı sonra find_emails bulur.
Web sitesi yalnızca teknoparkın kendi sayfasından alınır, tahmin edilmez.

Mevcut kayıtların başvuru durumuna dokunmaz (INSERT OR IGNORE).

Kullanım (backend klasöründe):
    uv run python -m scripts.import_ege_teknopark --dry-run            # sadece listeler
    uv run python -m scripts.import_ege_teknopark                      # veritabanına yazar
    uv run python -m scripts.import_ege_teknopark --only-software      # sadece yazılım kategorisi
"""

import argparse
import asyncio
import json
import re
import sqlite3
from datetime import datetime, timezone

from playwright.async_api import async_playwright

from app.storage.json_store import JsonStore
from app.storage.models import Company, ScrapedData
from scripts.common import COMPANIES_DIR, DB_PATH
from scripts.import_park import UA, slugify
from scripts.import_odtu_teknokent import core_name, domain, existing_index

SLUG = "ege_teknopark"
PARK_NAME = "Ege Teknopark (Ege Üniversitesi)"
BASE = "https://www.egeteknopark.com.tr"
LIST_URL = BASE + "/tr/firmalar"
SOFTWARE = "Yazılım ve Dijital Teknolojiler"

CARDS_JS = """() => [...document.querySelectorAll('article')].map(a => {
    // Kartta aynı profile giden 3 link var: logo/baş harf (collection-card-media), firma adı
    // (sınıfsız link) ve "Profili İncele" düğmesi. Ad, sınıfsız ve metni olan linkte.
    const links = [...a.querySelectorAll('a[href*="/firmalar/"]')];
    const link = links.find(x => !x.className && x.textContent.trim().length > 2)
              || links.find(x => !/media|button/.test(x.className) && x.textContent.trim().length > 2);
    const spans = [...a.querySelectorAll('span')].map(s => s.textContent.trim()).filter(Boolean);
    return link ? {slug: link.pathname.split('/').pop(), name: (link.textContent || '').trim(),
                   category: spans.find(s => s !== 'Yerleşik Firma' && s.length > 3 && !/^[A-ZÇĞİÖŞÜ]{1,3}$/.test(s)) || ''} : null;
}).filter(Boolean)"""

NEXT_JS = """() => {
    const n = [...document.querySelectorAll('a,button')].find(e => e.textContent.trim() === 'Sonraki');
    if (!n || n.disabled || n.getAttribute('aria-disabled') === 'true' || n.classList.contains('disabled')) return false;
    n.click(); return true;
}"""

DETAIL_JS = """async (slug) => {
    const h = await (await fetch('/tr/firmalar/' + slug)).text();
    const d = new DOMParser().parseFromString(h, 'text/html');
    d.querySelectorAll('script,style,nav,header,footer').forEach(s => s.remove());
    return d.body.textContent.replace(/\\s+/g, ' ').trim();
}"""

WEB_RE = re.compile(r"Web(?: Sitesi)?\s*:?\s*((?:https?://)?(?:www\.)?[a-z0-9-]+(?:\.[a-z0-9-]+)+[^\s]*)", re.I)
TITLE_RE = re.compile(r"Resmî Ticari Unvan\s+(.+?)(?:\s{2,}|$)")


def clean_web(url: str | None) -> str | None:
    if not url:
        return None
    url = url.strip().rstrip(".,;")
    if "egeteknopark" in url:
        return None
    if not url.startswith("http"):
        url = "https://" + url
    return url.rstrip("/")


def description(text: str, name: str) -> str:
    # Detay metni "Firmalar <UNVAN> <açıklama>..." diye başlar; ilk 600 karakter yeterli.
    t = re.sub(r"^Firmalar\s+", "", text)
    return t[:600]


async def fetch_rows(only_software: bool) -> list[dict]:
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await (await browser.new_context(user_agent=UA)).new_page()
        resp = await page.goto(LIST_URL, wait_until="networkidle", timeout=45000)
        print(f"🔎 {LIST_URL} → HTTP {resp.status if resp else '?'}")
        seen: dict[str, dict] = {}
        for _ in range(30):
            for r in await page.evaluate(CARDS_JS):
                seen.setdefault(r["slug"], r)
            if not await page.evaluate(NEXT_JS):
                break
            await page.wait_for_timeout(1500)
        rows = list(seen.values())
        print(f"📄 {len(rows)} firma kartı toplandı")
        if only_software:
            rows = [r for r in rows if r["category"] == SOFTWARE]
            print(f"💻 {len(rows)} tanesi '{SOFTWARE}'")
        for i, r in enumerate(rows, 1):
            try:
                text = await page.evaluate(DETAIL_JS, r["slug"])
            except Exception as e:  # noqa: BLE001
                print(f"  ⚠️ {r['slug']}: {e}")
                text = ""
            m = WEB_RE.search(text)
            r["web"] = clean_web(m.group(1)) if m else None
            r["about"] = description(text, r["name"])
            r["detail_url"] = f"{BASE}/tr/firmalar/{r['slug']}"
            if i % 20 == 0:
                print(f"  … {i}/{len(rows)} detay okundu")
        await browser.close()
    return rows


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--only-software", action="store_true")
    ap.add_argument("--reset", action="store_true",
                    help="önce bu kaynağın başvurulmamış (not_applied) kayıtlarını ve JSON dosyasını siler")
    args = ap.parse_args()

    rows = await fetch_rows(args.only_software)
    empty = [r for r in rows if not r["name"]]
    if empty:
        print(f"⚠️ {len(empty)} kartta firma adı okunamadı, bunlar atlanıyor: {[r['slug'] for r in empty][:10]}")
    print(f"🌐 {sum(1 for r in rows if r.get('web'))} firmanın detay sayfasında web sitesi yazıyor.")

    if args.reset and not args.dry_run:
        conn0 = sqlite3.connect(DB_PATH)
        n = conn0.execute("DELETE FROM companies WHERE source=? AND application_status='not_applied'", (SLUG,)).rowcount
        conn0.commit()
        conn0.close()
        jp = COMPANIES_DIR / f"{SLUG}.json"
        if jp.exists():
            jp.unlink()
        print(f"🧹 Eski {n} hatalı Ege Teknopark kaydı silindi (başvurulmuş kayıtlara dokunulmadı).")
    companies = [Company(
        id=f"{SLUG}_{slugify(r['name'])}", name=r["name"],
        sector=r["category"] or None, sector_tags=[r["category"]] if r["category"] else [],
        description=r["about"] or None, website=r["web"], detail_url=r["detail_url"],
        source=SLUG, source_name=PARK_NAME,
    ) for r in rows if r["name"]]
    # Başka bir teknoparkta zaten kayıtlı firmaya ikinci kez e-posta gitmesin.
    conn = sqlite3.connect(DB_PATH)
    by_dom, by_name = existing_index(conn, SLUG)
    skipped = []
    kept = []
    for c in companies:
        hit = (by_dom.get(domain(c.website)) if domain(c.website) else None) or (by_name.get(core_name(c.name)) if core_name(c.name) else None)
        (skipped.append((c.name, hit)) if hit else kept.append(c))
    companies = kept
    print(f"↷ {len(skipped)} firma başka bir kaynakta zaten kayıtlı, atlandı.")
    for name, (oname, src, status) in skipped:
        print(f"  ↷ {name[:60]}  ==  {oname[:40]} [{src}, {status}]")
    print(f"🏢 {len(companies)} firma; {sum(1 for c in companies if c.website)} tanesinde web sitesi var.")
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
