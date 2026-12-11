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

from app.campaign import relevance as _rel
from scripts.common import OUTBOX_DIR, STRONG_SOFT, has_website, is_software_company, tr_upper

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


def term_hits(text: str) -> set[str]:
    return _rel.term_hits(text, TERMS)


def classify(companies: list[dict], fetch: bool = True, workers: int = 8) -> dict[str, dict]:
    """{id: {"relevant": bool, "why": str}} döndürür; sonuçları önbelleğe yazar.
    Mantık app/campaign/relevance.classify'da (uygulamadaki kampanya da onu kullanır)."""
    return _rel.classify(companies, TERMS, min_hits=2, strong_name_words=STRONG_SOFT,
                         fallback=is_software_company, fetch_site=fetch, has_website=has_website,
                         cache_path=CACHE_PATH, workers=workers, upper=tr_upper)
