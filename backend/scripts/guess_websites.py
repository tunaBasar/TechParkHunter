"""Web sitesi kayıtlı olmayan şirketler (özellikle DEPARK) için alan adı tahmini.

Firma adından marka kelimesini çıkarır (ALCANEX YAZILIM ... → "alcanex"),
<marka>.com.tr / .com / .net / .io / .ai alan adlarını dener ve SADECE açılan
sayfanın başlığında ya da metninde marka adı geçiyorsa kabul eder. Emin
olunamayanlar boş bırakılır; hiçbir tahmin doğrulanmadan kaydedilmez.

Kullanım (backend klasöründe):
    uv run python -m scripts.guess_websites --sources depark            # sadece rapor
    uv run python -m scripts.guess_websites --sources depark --apply    # DB'ye yaz

Rapor: data/outbox/guess_websites_<tarih>.json  ({id: url}) — kontrol edip
yanlış olanları silebilir, sonra find_emails'e --websites-file ile verebilirsin.
"""

import argparse
import json
import re
import unicodedata
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from app.ai.email_template_v2 import short_company_name
from scripts.common import (
    EXCLUDED_SOURCES,
    OUTBOX_DIR,
    db_connect,
    has_website,
    is_software_company,
    load_companies,
    update_company,
)

TLDS = [".com.tr", ".com", ".net", ".io", ".ai", ".tech", ".co"]
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"
# Çok genel marka kelimeleri: bunlarla tahmin yapılmaz (yanlış şirkete gitme riski).
TOO_GENERIC = {"data", "ceo", "meta", "norm", "soho", "pointer", "ted", "large", "level",
               "drama", "the", "yes", "time", "room", "ege", "pia", "global", "nh", "12",
               "dijital", "digital", "delta", "nature", "patron", "lime", "mage", "zentech",
               "cevher", "arete", "yada", "metadata", "innovia", "iber", "cntr", "dmed",
               "vinter", "ennova", "meha", "polisome", "smart", "akilli", "teknoloji", "tech",
               "soft", "sistem", "inovasyon", "merkez", "proje", "nesan", "ruff"}
# Sayfa Türkçe bir şirket sitesi mi? (yabancı/alakasız sitelerde marka kelimesi
# tesadüfen geçebilir; nature.com, semafor.com gibi)
TR_MARKERS = ("hakkimizda", "iletisim", "turkiye", "izmir", "isparta", "ankara", "kocaeli",
              "antalya", "teknopark", "teknokent", "anonim", "sirketi", "yazilim")


def ascii_slug(text: str) -> str:
    text = text.replace("ı", "i").replace("İ", "I")
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", text.lower())


def brands_of(name: str) -> list[str]:
    short = short_company_name(name)
    first = ascii_slug(short.split()[0]) if short else ""
    whole = ascii_slug(short)
    out = []
    for cand in (whole, first):
        if len(cand) >= 4 and cand not in TOO_GENERIC and cand not in out:
            out.append(cand)
    return out


def fetch(url: str) -> str | None:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=10) as r:
            if r.status >= 400:
                return None
            return r.read(300_000).decode("utf-8", "ignore")
    except Exception:
        return None


def check(brands: list[str]) -> str | None:
    for brand in brands:
        url = _check_one(brand)
        if url:
            return url
    return None


def _check_one(brand: str) -> str | None:
    for tld in TLDS:
        for host in (f"www.{brand}{tld}", f"{brand}{tld}"):
            html = fetch(f"https://{host}")
            if not html:
                continue
            text = ascii_slug(re.sub(r"<[^>]+>", " ", html[:200_000]))
            turkish = tld.endswith(".tr") or any(m in text for m in TR_MARKERS)
            if brand in text and turkish:
                return f"https://{host}"
            break  # alan adı açıldı ama marka geçmiyor → bu TLD'yi bırak
    return None


def recheck(conn, path: str) -> None:
    from pathlib import Path
    guesses = json.loads(Path(path).read_text(encoding="utf-8"))
    by_id = {c["id"]: c for c in load_companies(conn)}
    removed = 0
    for cid, url in guesses.items():
        c = by_id.get(cid)
        if not c or c.get("application_status") != "not_applied" or c.get("website") != url:
            continue
        host = url.split("//", 1)[-1].replace("www.", "")
        brand = next((b for b in brands_of(c["name"]) if host.startswith(b)), None)
        ok = bool(brand) and check([brand]) is not None
        if not ok:
            update_company(conn, c, {"website": "", "contact_email": None})
            removed += 1
            print(f"  ✗ kaldırıldı: {c['name'][:55]} ({url})")
    print(f"🧹 {removed} şüpheli tahmin temizlendi; kalanlar doğrulandı.")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sources", nargs="*")
    ap.add_argument("--software-only", action="store_true",
                    help="Sadece adında yazılım geçenler (varsayılan: hepsi; ilgi filtresi sonra siteye bakarak karar verir)")
    ap.add_argument("--apply", action="store_true", help="Bulunanları DB'ye yaz")
    ap.add_argument("--recheck", help="Önceki guess_websites_*.json dosyasındaki tahminleri yeni "
                    "kurallarla tekrar doğrula; geçemeyenlerin site ve e-postasını sil")
    args = ap.parse_args()

    conn = db_connect()
    if args.recheck:
        recheck(conn, args.recheck)
        return
    companies = [
        c for c in load_companies(conn)
        if c.get("application_status") == "not_applied"
        and not has_website(c)
        and c.get("source") not in EXCLUDED_SOURCES
        and (not args.sources or c.get("source") in args.sources)
        and (not args.software_only or is_software_company(c))
    ]
    jobs = [(c, brands_of(c["name"])) for c in companies]
    jobs = [(c, b) for c, b in jobs if b]
    print(f"🌐 {len(jobs)} şirket için alan adı denenecek "
          f"({len(companies) - len(jobs)} şirkette marka adı çok genel, atlandı).")

    found: dict[str, str] = {}
    with ThreadPoolExecutor(max_workers=8) as ex:
        for (c, b), url in zip(jobs, ex.map(lambda j: check(j[1]), jobs)):
            if url:
                found[c["id"]] = url
                print(f"  ✓ {c['name'][:55]} → {url}")

    OUTBOX_DIR.mkdir(parents=True, exist_ok=True)
    out = OUTBOX_DIR / f"guess_websites_{datetime.now():%Y%m%d_%H%M}.json"
    out.write_text(json.dumps(found, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n✅ {len(found)}/{len(jobs)} şirkette site doğrulandı. Rapor: {out}")

    if args.apply:
        by_id = {c["id"]: c for c in companies}
        for cid, url in found.items():
            update_company(conn, by_id[cid], {"website": url})
        print("💾 Web siteleri veritabanına yazıldı.")


if __name__ == "__main__":
    main()
