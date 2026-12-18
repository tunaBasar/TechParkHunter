"""Firma web sitesi doğrulaması: tahmin edilen ya da aramayla bulunan site gerçekten bu firmanın mı?

Sayfanın başlığı, meta açıklaması, schema.org Organization bilgisi, alt bilgi (footer) ve
iletişim/hakkımızda sayfası metninden 0-1 arası güven puanı çıkar:
- Firma unvanındaki ayırt edici kelimeler (A.Ş., Ltd., Teknoloji, Yazılım gibi genel kelimeler
  sayılmaz) sitede geçiyor mu; başlıkta/kurum adında geçmesi daha güçlüdür. Alan adı ve e-posta
  içindeki geçişler sayılmaz (atlasfor.com sitesinde "atlasfor" yazması kanıt değildir).
- Adres teknoparkla ya da parkın şehriyle uyuşuyor mu; başka bir şehir açıkça geçiyorsa puan düşer.
- Kumar, casino, bahis gibi spam içerik varsa site reddedilir.
Eşiğin altındaki site "doğrulanmamış" kalır: kaydedilir ama otomatik kabul edilmez, e-postası
kampanyaya girmez. `fetch` enjekte edilebilir (testler ağa çıkmaz).
"""

from __future__ import annotations

import html as htmllib
import json
import re
from typing import Callable
from urllib.parse import urljoin, urlparse

from app.campaign.textutil import fold_lower

Fetch = Callable[[str], "str | None"]

VERIFIED_MIN = 0.65
SOURCES = ("list", "search", "domain_guess", "user")

# Unvanda sık geçen, firmayı ayırt etmeyen kelimeler (fold_lower biçiminde).
GENERIC = {
    "a", "s", "as", "anonim", "sirketi", "sirket", "ltd", "sti", "limited", "koll", "kollektif", "ve",
    "ortaklari", "inc", "llc", "gmbh", "co", "corp", "the", "and",
    "teknoloji", "teknolojileri", "teknolojiler", "teknolojik", "technology", "technologies", "tech",
    "yazilim", "software", "bilisim", "sistem", "sistemleri", "sistemler", "systems", "sanayi", "san",
    "ticaret", "tic", "danismanlik", "consulting", "hizmetleri", "hizmet", "muhendislik", "engineering",
    "dijital", "digital", "inovasyon", "innovation", "arastirma", "gelistirme", "ar", "ge", "arge",
    "ur", "urge", "yapay", "zeka", "ai", "elektronik", "otomasyon", "cozumleri", "cozumler", "cozum",
    "bilgi", "teknik", "endustri", "endustriyel", "grup", "holding", "ithalat", "ihracat", "pazarlama",
    "uretim", "imalat", "egitim", "yatirim", "proje", "projeleri", "merkezi", "ic", "dis",
    # faaliyet alanı kelimeleri: firmayı değil işi anlatır
    "bilgisayar", "donanim", "musavirlik", "saglik", "sube", "subesi", "analiz", "medikal", "enerji",
    "savunma", "havacilik", "uzay", "otomotiv", "makine", "makina", "kimya", "gida", "tarim", "ilac",
    "biyoteknoloji", "telekom", "telekomunikasyon", "iletisim", "haberlesme", "elektrik", "mekanik",
    "mekatronik", "robotik", "siber", "guvenlik", "bulut", "veri", "yonetim", "insaat", "mimarlik", "tasarim",
    "medya", "reklam", "oyun", "laboratuvar", "laboratuvari", "akilli", "smart", "solutions", "solution",
    "bilimsel", "akademi", "turizm", "lojistik", "finans", "sigorta", "organizasyon", "yayincilik",
    "uluslararasi", "international", "global", "group", "company", "servis", "hizmetler", "urunleri",
    "malzeme", "malzemeleri", "cihaz", "cihazlari", "ekipman", "ekipmanlari", "kontrol", "olcum",
    "network", "networks", "web", "mobil", "mobile", "internet", "online", "data", "cloud",
}

# Park adı içinde konum sayılmayan kelimeler.
PARK_GENERIC = {"universitesi", "universite", "teknokent", "teknokenti", "teknopark", "teknoparki", "teknoloji",
                "gelistirme", "bolgesi", "tgb", "ar", "ge", "binasi", "osb", "ve", "the", "bilimpark"}

# Bilinen parkların adres kelimeleri (fold_lower). Ad ve şehir ayrıca otomatik eklenir.
PARK_PLACES: dict[str, tuple[str, ...]] = {
    "depark": ("depark", "dokuz eylul", "tinaztepe", "buca", "adatepe"),
    "teknopark_izmir": ("teknopark izmir", "urla", "gulbahce", "iyte"),
    "izmir_bilimpark": ("bilimpark", "itob", "ekonomi universitesi", "menderes"),
    "itu_ari": ("ari teknokent", "maslak", "ayazaga"),
    "teknopark_istanbul": ("teknopark istanbul", "pendik", "kurtkoy"),
    "bilkent_cyberpark": ("cyberpark", "bilkent"),
    "ostim_teknopark": ("ostim",),
    "yildiz_teknopark": ("yildiz teknopark", "davutpasa", "esenler"),
    "gosb_teknopark": ("gosb", "gebze"),
}

# Şehirlerin ilçe ve semtleri: parkın şehri için konum kanıtı sayılır.
CITY_PLACES: dict[str, tuple[str, ...]] = {
    "izmir": ("izmir", "buca", "bornova", "urla", "cigli", "karsiyaka", "konak", "bayrakli", "gaziemir",
              "menderes", "narlidere", "balcova", "torbali", "kemalpasa", "tinaztepe", "gulbahce", "alsancak"),
    "istanbul": ("istanbul", "maslak", "levent", "sisli", "besiktas", "kadikoy", "atasehir", "umraniye",
                 "pendik", "kartal", "beylikduzu", "esenyurt", "sariyer", "uskudar", "bakirkoy", "tuzla"),
    "ankara": ("ankara", "cankaya", "ostim", "bilkent", "yenimahalle", "etimesgut", "sincan"),
    "kocaeli": ("kocaeli", "gebze", "izmit", "golcuk", "darica", "kartepe"),
    "bursa": ("bursa", "nilufer", "osmangazi", "gorukle"),
}

# Başka şehir denetimi: il adları (ikinci anlamı yaygın olanlar çıkarıldı) ve sık geçen ilçeler.
_PROVINCES = (
    "Adana", "Adıyaman", "Afyonkarahisar", "Aksaray", "Amasya", "Ankara", "Antalya", "Ardahan", "Artvin",
    "Balıkesir", "Bartın", "Bayburt", "Bilecik", "Bingöl", "Bitlis", "Bolu", "Burdur", "Bursa", "Çanakkale",
    "Çankırı", "Çorum", "Denizli", "Diyarbakır", "Düzce", "Edirne", "Elazığ", "Erzincan", "Erzurum",
    "Eskişehir", "Gaziantep", "Giresun", "Gümüşhane", "Hakkari", "Hatay", "Iğdır", "Isparta", "İstanbul",
    "İzmir", "Kahramanmaraş", "Karabük", "Karaman", "Kastamonu", "Kayseri", "Kırıkkale", "Kırklareli",
    "Kırşehir", "Kilis", "Kocaeli", "Konya", "Kütahya", "Malatya", "Manisa", "Mardin", "Mersin", "Muğla",
    "Nevşehir", "Niğde", "Osmaniye", "Rize", "Sakarya", "Samsun", "Siirt", "Sinop", "Sivas", "Şanlıurfa",
    "Şırnak", "Tekirdağ", "Trabzon", "Tunceli", "Uşak", "Yalova", "Yozgat", "Zonguldak",
)
_DISTRICTS = {"Beylikdüzü": "İstanbul", "Esenyurt": "İstanbul", "Maslak": "İstanbul", "Kadıköy": "İstanbul",
              "Ümraniye": "İstanbul", "Ataşehir": "İstanbul", "OSTİM": "Ankara", "Gebze": "Kocaeli",
              "Gölcük": "Kocaeli", "İzmit": "Kocaeli", "Nilüfer": "Bursa"}
CITY_NAMES: dict[str, str] = {fold_lower(p): p for p in _PROVINCES}
CITY_NAMES.update({fold_lower(d): c for d, c in _DISTRICTS.items()})

# Sabit hat alan kodları: adres yazılmamış sitelerde telefon şehri gösterir (cep, 850 ve 444 sayılmaz).
AREA_CODES = {
    "212": "İstanbul", "216": "İstanbul", "312": "Ankara", "232": "İzmir", "262": "Kocaeli", "224": "Bursa",
    "242": "Antalya", "266": "Balıkesir", "286": "Çanakkale", "246": "Isparta", "370": "Karabük", "332": "Konya",
    "252": "Muğla", "284": "Edirne", "272": "Afyonkarahisar", "222": "Eskişehir", "322": "Adana",
    "342": "Gaziantep", "352": "Kayseri", "362": "Samsun", "462": "Trabzon", "258": "Denizli", "236": "Manisa",
    "264": "Sakarya", "282": "Tekirdağ", "324": "Mersin", "412": "Diyarbakır", "442": "Erzurum", "226": "Yalova",
    "228": "Bilecik", "274": "Kütahya", "276": "Uşak", "248": "Burdur", "256": "Aydın", "380": "Düzce",
}
_PHONE = re.compile(r"(?:\+\s?90|\b0)[\s\-.(]*(\d{3})[\s\-.)]*\d{3}[\s\-.]*\d{2}[\s\-.]*\d{2}\b")


def phone_cities(text: str) -> list[str]:
    return list(dict.fromkeys(AREA_CODES[c] for c in _PHONE.findall(text or "") if c in AREA_CODES))

SPAM_TERMS = ("casino", "kumar", "bahis", "canli bahis", "poker", "rulet", "jackpot", "deneme bonusu",
              "slot oyun", "betting", "sportsbook", "sweet bonanza", "free spins", "escort", "viagra", "cialis")

_URLISH = re.compile(r"\S+@\S+|https?://\S+|www\.\S+|\b[\w-]+\.(?:com|net|org|ai|tech|io|co|biz|info|app|dev)"
                     r"(?:\.tr)?\b", re.I)
_TAG = re.compile(r"<[^>]+>")
_DROP = re.compile(r"<(script|style|noscript|svg)\b[^>]*>.*?</\1\s*>", re.S | re.I)
_LDJSON = re.compile(r"<script[^>]+application/ld\+json[^>]*>(.*?)</script>", re.S | re.I)
_LINK = re.compile(r"<a\b[^>]*href=[\"']([^\"'#]+)[\"'][^>]*>(.*?)</a>", re.S | re.I)
_INFO_PAGES = ("iletisim", "hakkimizda", "kurumsal", "contact", "about", "bize-ulasin")


# ---- metin çıkarma ----

def _text(fragment: str) -> str:
    return re.sub(r"\s+", " ", htmllib.unescape(_TAG.sub(" ", fragment))).strip()


def _meta(html: str, key: str) -> str:
    for pat in (rf"<meta[^>]+(?:name|property)=[\"']{key}[\"'][^>]*content=[\"']([^\"']*)[\"']",
                rf"<meta[^>]+content=[\"']([^\"']*)[\"'][^>]*(?:name|property)=[\"']{key}[\"']"):
        m = re.search(pat, html, re.I)
        if m:
            return htmllib.unescape(m.group(1))
    return ""


def _org_texts(html: str) -> tuple[list[str], list[str]]:
    """schema.org Organization: (adlar, adres metinleri)."""
    names, addrs = [], []

    def walk(o):
        if isinstance(o, list):
            for x in o:
                walk(x)
        elif isinstance(o, dict):
            t = o.get("@type")
            types = t if isinstance(t, list) else [t]
            if any(str(x) in ("Organization", "Corporation", "LocalBusiness", "Company", "ProfessionalService")
                   for x in types):
                for k in ("name", "legalName", "alternateName"):
                    if isinstance(o.get(k), str):
                        names.append(o[k])
                a = o.get("address")
                if a:
                    addrs.append(json.dumps(a, ensure_ascii=False) if not isinstance(a, str) else a)
            for v in o.values():
                if isinstance(v, (list, dict)):
                    walk(v)

    for raw in _LDJSON.findall(html):
        try:
            walk(json.loads(raw.strip()))
        except Exception:  # noqa: BLE001  bozuk JSON-LD yok sayılır
            continue
    return names, addrs


def page_parts(html: str) -> dict:
    """Puanlamada kullanılan bölümler (ham metin): strong (başlık, meta, kurum adı, footer, ©), body,
    raw (gizli bağlantılar dahil tüm metin: spam denetimi için)."""
    html = html or ""
    title = _text(m.group(1)) if (m := re.search(r"<title[^>]*>(.*?)</title>", html, re.S | re.I)) else ""
    names, addrs = _org_texts(html)
    clean = _DROP.sub(" ", html)
    footer = " ".join(_text(f) for f in re.findall(r"<footer\b[^>]*>(.*?)</footer>", clean, re.S | re.I))
    body = _text(clean)
    copyright_ = " ".join(re.findall(r"(?:©|&copy;|copyright)[^<]{0,120}", html, re.I))
    strong = " | ".join(x for x in (title, _meta(html, "description"), _meta(html, "og:site_name"),
                                    _meta(html, "og:title"), " ".join(names), _text(copyright_), footer) if x)
    return {"title": title, "strong": strong, "address": " ".join(addrs) + " " + footer, "body": body,
            "raw": _text(re.sub(r"<(style|svg)\b[^>]*>.*?</\1\s*>", " ", html, flags=re.S | re.I))}


def info_links(html: str, base: str, limit: int = 2) -> list[str]:
    """Aynı sitedeki iletişim/hakkımızda sayfaları (adres ve unvan çoğunlukla oradadır)."""
    host = urlparse(base).netloc.lower().removeprefix("www.")
    out: list[str] = []
    for href, label in _LINK.findall(html or ""):
        key = fold_lower(href + " " + _text(label)).replace(" ", "-")
        if not any(k in key for k in _INFO_PAGES):
            continue
        url = urljoin(base, href.strip())
        u = urlparse(url)
        if u.scheme not in ("http", "https") or u.netloc.lower().removeprefix("www.") != host:
            continue
        if url not in out:
            out.append(url)
        if len(out) >= limit:
            break
    return out


# ---- puanlama ----

def name_tokens(name: str) -> list[str]:
    """Unvanın ayırt edici kelimeleri (genel ve hukuki kelimeler hariç). İlki marka sayılır; şehir adları
    başka kelime varsa çıkarılır (İzmir'deki her site "izmir" içerir)."""
    words = re.split(r"[^a-z0-9]+", fold_lower(name))
    out = [w for w in words if len(w) >= 2 and w not in GENERIC and not w.isdigit()]
    out = list(dict.fromkeys(out))
    no_city = [w for w in out if w not in CITY_NAMES]
    return no_city or out


def _norm(text: str) -> str:
    """Alan adı ve e-postalar çıkarılmış, katlanmış metin."""
    return " " + re.sub(r"[^a-z0-9]+", " ", fold_lower(_URLISH.sub(" ", text or ""))) + " "


def _has(norm: str, phrase: str) -> bool:
    return f" {phrase} " in norm


def park_places(park: dict) -> tuple[list[str], list[str]]:
    """(park kelimeleri: güçlü konum kanıtı, şehir kelimeleri: zayıf konum kanıtı)."""
    slug = park.get("slug") or ""
    name = park.get("name") or ""
    strong = list(PARK_PLACES.get(slug, ()))
    for seg in re.split(r"[—–()\-]", name):
        s = " ".join(w for w in re.split(r"[^a-z0-9]+", fold_lower(seg)) if w)
        words = [w for w in s.split() if w not in PARK_GENERIC]
        if words and len(" ".join(words)) >= 4:
            strong.append(" ".join(words) if len(words) > 1 else words[0])
    for w in re.findall(r"\b[A-ZÇĞİÖŞÜ]{4,}\b", name):  # DEPARK, OSTİM, BAUNTEK gibi kısaltmalar
        strong.append(fold_lower(w))
    city = fold_lower(park.get("city") or "")
    weak = list(CITY_PLACES.get(city, (city,) if city else ()))
    strong = [s for s in dict.fromkeys(strong) if s and s not in weak]
    return strong, weak


def score_pages(pages: list[str], company: dict, park: dict | None = None) -> dict:
    """Bir sitenin sayfalarından (ilki ana sayfa) güven puanı: {confidence, verified, reasons, spam}."""
    park = park or {}
    parts = [page_parts(h) for h in pages if h]
    if not parts:
        return {"confidence": 0.0, "verified": False, "reasons": ["Site açılamadı"], "spam": False}
    raw = fold_lower(" ".join(p["raw"] for p in parts))
    spam = [t for t in SPAM_TERMS if re.search(rf"\b{re.escape(t)}\b", raw)]
    if spam:
        return {"confidence": 0.0, "verified": False, "reasons": [f"Spam içerik: {', '.join(spam[:3])}"],
                "spam": True}

    reasons: list[str] = []
    strong = _norm(" ".join(p["strong"] for p in parts))
    anyw = _norm(" ".join(p["strong"] + " " + p["body"] for p in parts))
    toks = name_tokens(company.get("name") or "")
    score = 0.0
    if toks:
        # Marka (ilk ayırt edici kelime) asıl kanıttır; geri kalanı eksikse az düşer. Tümü sırayla
        # bitişik ya da yan yana geçiyorsa (UniqueID, Time Reactor) küçük bir artı.
        joined = "".join(toks)
        compact_strong, compact_any = strong.replace(" ", ""), anyw.replace(" ", "")
        if len(toks) > 1 and joined in compact_strong:
            found_s = found_a = set(toks)
        elif len(toks) > 1 and joined in compact_any:
            found_a, found_s = set(toks), {t for t in toks if _has(strong, t)}
        else:
            found_a = {t for t in toks if _has(anyw, t)}
            found_s = {t for t in toks if _has(strong, t)}
        brand, rest = toks[0], toks[1:]
        cov_a, cov_s = len(found_a) / len(toks), len(found_s) / len(toks)
        if brand in found_a:
            score += 0.35 + (0.25 if brand in found_s else 0.0)
            if rest:
                score -= 0.1 * sum(t not in found_a for t in rest) / len(rest)
        else:
            score += 0.2 * cov_a  # marka yok, yalnız ikincil kelimeler: zayıf
        if len(toks) > 1 and cov_a == 1 and (_has(anyw, " ".join(toks)) or joined in compact_any):
            score += 0.1
        if cov_a == 0:
            reasons.append("Firma adı sitede geçmiyor")
        elif cov_a < 1:
            reasons.append("Adın bir kısmı sitede geçmiyor: " + ", ".join(t for t in toks if t not in found_a))
        else:
            reasons.append("Firma adı başlıkta geçiyor" if cov_s == 1 else "Firma adı sitede geçiyor")
    else:
        reasons.append("Unvanda ayırt edici kelime yok")

    loc_raw = " ".join(p["address"] + " " + p["body"] + " " + p["strong"] for p in parts)
    loc = _norm(loc_raw)
    phones = phone_cities(loc_raw)
    p_strong, p_weak = park_places(park)
    hit_park = next((w for w in p_strong if _has(loc, w)), None)
    hit_city = next((w for w in p_weak if _has(loc, w)), None)
    if not hit_city and park.get("city") and park["city"] in phones:
        hit_city = fold_lower(park["city"])
    if hit_park:
        score += 0.3
        reasons.append(f"Adres teknoparkla uyuşuyor: {hit_park}")
    elif hit_city:
        score += 0.2
        reasons.append(f"Şehir uyuşuyor: {CITY_NAMES.get(hit_city, hit_city)}")
    else:
        city = fold_lower(park.get("city") or "")
        others = [c for c in CITY_NAMES if c != city and CITY_NAMES[c] != (park.get("city") or "") and _has(loc, c)]
        shown = list(dict.fromkeys([CITY_NAMES[c] for c in others] + [p for p in phones if p != park.get("city")]))
        if shown:
            score -= 0.3
            reasons.append("Adres başka şehirde: " + ", ".join(shown[:3]))
        elif park:
            reasons.append("Adres bulunamadı")
    conf = round(max(0.0, min(1.0, score)), 2)
    return {"confidence": conf, "verified": conf >= VERIFIED_MIN, "reasons": reasons, "spam": False}


def verify_site(url: str, company: dict, park: dict | None = None, *, fetch: Fetch | None = None) -> dict:
    """Siteyi indirip (ana sayfa + en çok iki iletişim/hakkımızda sayfası) puanlar."""
    if fetch is None:
        from app.campaign.websites import fetch as default_fetch
        fetch = default_fetch
    url = url if url.startswith("http") else f"https://{url}"
    home = fetch(url)
    if not home and "://www." not in url:
        home = fetch(url.replace("://", "://www.", 1))
    pages = [home] if home else []
    if home:
        for link in info_links(home, url):
            extra = fetch(link)
            if extra:
                pages.append(extra)
    return score_pages(pages, company, park)


# ---- alan adı ve e-posta ----

_SECOND_LEVEL = {"com.tr", "net.tr", "org.tr", "gen.tr", "biz.tr", "info.tr", "web.tr", "av.tr", "bel.tr",
                 "edu.tr", "gov.tr", "k12.tr", "name.tr", "tel.tr", "co.uk", "org.uk", "ac.uk", "com.au",
                 "co.nz", "co.jp", "com.br", "co.za", "com.cn", "co.in", "com.de"}


def registrable(host_or_url: str) -> str:
    """Kayıtlı alan adı: www.uniqueid.com.tr -> uniqueid.com.tr, mail.firma.io -> firma.io."""
    s = (host_or_url or "").strip().lower()
    if "@" in s:
        s = s.rsplit("@", 1)[1]
    if "://" in s or "/" in s:
        s = urlparse(s if "://" in s else f"https://{s}").netloc
    s = s.split(":")[0].strip(".").removeprefix("www.")
    parts = [p for p in s.split(".") if p]
    if len(parts) >= 3 and ".".join(parts[-2:]) in _SECOND_LEVEL:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def email_warning(email: str, website: str) -> str:
    """E-postanın alan adı sitenin alan adından farklıysa uyarı metni, değilse ""."""
    email = (email or "").strip().lower()
    if "@" not in email or not (website or "").strip():
        return ""
    edom, sdom = registrable(email), registrable(website)
    if edom and sdom and edom != sdom:
        return f"E-posta alan adı ({edom}) sitenin alan adından ({sdom}) farklı"
    return ""


def looks_guessed(website: str, name: str) -> bool:
    """Kaynağı bilinmeyen eski kayıt: adres, alan adı tahmininin üreteceği biçimde mi
    (https://[www.]<marka><tld>, yol yok)?"""
    from app.campaign.websites import TLDS, brands_of

    u = urlparse(website if "://" in website else f"https://{website}")
    if u.path not in ("", "/") or u.query:
        return False
    host = u.netloc.lower().removeprefix("www.")
    return any(host == f"{b}{tld}" for b in brands_of(name) for tld in TLDS)
