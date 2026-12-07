"""Şirket, adaya (backend/yazılım) uygun bir iş yapıyor mu?

Şirketin asıl alanı yazılım olmak zorunda değil: medikal, enerji, savunma ya da
makine firması da olsa yazılım, otomasyon, gömülü sistem, veri/yapay zeka,
web/mobil platform gibi işler yapıyorsa "ilgili" sayılır.

Karar sırası:
1) Adında güçlü bir yazılım kelimesi varsa (YAZILIM, BİLİŞİM, SOFTWARE...) → ilgili.
2) Değilse ad + açıklama + web sitesinin ana sayfası/hakkımızda metninde
   aşağıdaki terimlerden en az 2 farklısı geçiyorsa → ilgili.
3) Sitesi yoksa ya da açılmıyorsa → yalnızca ada göre (common.is_software_company).

Site taramaları data/outbox/relevance_cache.json'da saklanır; tekrar çalıştırmak hızlıdır.
"""

import json
import re
import unicodedata
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from scripts.common import OUTBOX_DIR, STRONG_SOFT, has_website, is_software_company, tr_upper

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"
CACHE_PATH = OUTBOX_DIR / "relevance_cache.json"

# ASCII'ye indirgenmiş, küçük harf terimler
TERMS = [
    "yazilim", "software", "web uygulama", "mobil uygulama", "mobile app", "uygulama gelistir",
    "platform", "saas", "bulut", "cloud", "yapay zeka", "artificial intelligence", "makine ogren",
    "machine learning", "derin ogren", "deep learning", "veri analiz", "veri bilim", "data analytics",
    "buyuk veri", "big data", "iot", "nesnelerin interneti", "gomulu", "embedded", "firmware",
    "otomasyon", "automation", "scada", "plc", "dijital donusum", "digital transformation", "api",
    "backend", "full stack", "fullstack", "devops", "siber", "cyber", "erp", "crm", "simulasyon",
    "simulation", "goruntu isleme", "image processing", "computer vision", "bilgisayarli goru",
    "robotik", "robotic", "kontrol yazilim", "e-ticaret", "e-commerce", "oyun gelistir",
    "game develop", "bilgi sistem", "information system", "algoritma", "algorithm", "dashboard",
    "veritabani", "database", "uzaktan izleme", "remote monitoring", "takip sistem", "akilli sistem",
]


def _fold(text: str) -> str:
    text = (text or "").replace("ı", "i").replace("İ", "I")
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", text)


def _fetch_text(url: str) -> str:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=10) as r:
            html = r.read(400_000).decode("utf-8", "ignore")
    except Exception:
        return ""
    html = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html, flags=re.S | re.I)
    return re.sub(r"<[^>]+>", " ", html)


def _site_text(website: str) -> str:
    base = website.rstrip("/")
    if not base.startswith("http"):
        base = "https://" + base
    parts = [_fetch_text(base)]
    for path in ("/hakkimizda", "/about", "/about-us", "/urunler", "/products", "/hizmetler", "/services"):
        if sum(len(p) for p in parts) > 60_000:
            break
        parts.append(_fetch_text(base + path))
    return " ".join(parts)


def term_hits(text: str) -> set[str]:
    folded = _fold(text)
    return {t for t in TERMS if re.search(r"(?<![a-z])" + re.escape(t), folded)}


def _load_cache() -> dict:
    try:
        return json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def classify(companies: list[dict], fetch: bool = True, workers: int = 8) -> dict[str, dict]:
    """{id: {"relevant": bool, "why": str}} döndürür; sonuçları önbelleğe yazar."""
    cache = _load_cache()
    result: dict[str, dict] = {}
    to_fetch = []
    for c in companies:
        name_up = tr_upper(c.get("name", ""))
        if any(k in name_up for k in STRONG_SOFT):
            result[c["id"]] = {"relevant": True, "why": "adında yazılım/bilişim geçiyor"}
            continue
        base_hits = term_hits(" ".join(str(c.get(k) or "") for k in ("name", "sector", "description")))
        if len(base_hits) >= 2:
            result[c["id"]] = {"relevant": True, "why": ", ".join(sorted(base_hits)[:4])}
            continue
        if fetch and has_website(c):
            key = c["website"]
            if key in cache:
                hits = set(cache[key])
                result[c["id"]] = {"relevant": len(hits) >= 2,
                                   "why": "site: " + (", ".join(sorted(hits)[:4]) or "ilgili terim yok")}
            else:
                to_fetch.append(c)
            continue
        ok = is_software_company(c)
        result[c["id"]] = {"relevant": ok, "why": "sadece ada göre (site yok)"}

    if to_fetch:
        print(f"🔍 {len(to_fetch)} şirketin web sitesi ilgi alanı için taranıyor...")
        with ThreadPoolExecutor(max_workers=workers) as ex:
            texts = list(ex.map(lambda c: _site_text(c["website"]), to_fetch))
        for c, text in zip(to_fetch, texts):
            if not text.strip():
                ok = is_software_company(c)
                result[c["id"]] = {"relevant": ok, "why": "site açılmadı, ada göre"}
                continue
            hits = term_hits(text)
            cache[c["website"]] = sorted(hits)
            result[c["id"]] = {"relevant": len(hits) >= 2,
                               "why": "site: " + (", ".join(sorted(hits)[:4]) or "ilgili terim yok")}
        OUTBOX_DIR.mkdir(parents=True, exist_ok=True)
        CACHE_PATH.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
    return result
