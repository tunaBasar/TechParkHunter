"""Arama planı: telefonun LinkedIn ve Indeed'de arayacağı anahtar kelimeler, yerler, seviyeler.

Plan kullanıcının ayarlarında (`app_settings`, anahtar `search_plan`) saklanır; koda gömülü
tercih yoktur. Yapay zeka (`evaluate` görevi sağlayıcısı) Arama Profili metninden plan önerir.
Arama Profili değişince plan `stale: true` işaretlenir.

Adres üretimi (`phone_urls`): yalnız gerçek sayfada denenmiş parametreler kullanılır
(LinkedIn jobs-guest: keywords, location, f_E, f_WT, f_TPR, start; Indeed: q, l, sort, fromage).
Pencere artımlı: son tamamlanmış arama 24 saatten yeniyse 1 gün.
"""

from __future__ import annotations

import unicodedata
from datetime import datetime, timezone
from urllib.parse import quote, urlencode

KEY = "search_plan"
MODES = ("office", "remote", "any")
LEVELS = ("intern", "entry", "junior")
SOURCES = ("ai", "user")
MAX_KEYWORDS = 8
MAX_PLACES = 6
MAX_KEYWORD_LEN = 80
MAX_PLACE_LEN = 80
MAX_DAYS = 30

LINKEDIN_MAX_URLS = 12
INDEED_MAX_URLS = 12
LINKEDIN_LIST = "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
LINKEDIN_DETAIL = "https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{id}"
LINKEDIN_PAGE_SIZE = 10  # jobs-guest liste yanıtı sayfa başına 10 kart
LINKEDIN_PAGES = 2
INDEED_BASE = "https://tr.indeed.com/jobs"
# LinkedIn deneyim süzgeci: 1 staj, 2 giriş seviyesi, 3 associate.
LINKEDIN_F_E = {"intern": "1", "entry": "2", "junior": "3"}
LINKEDIN_REMOTE = "2"  # f_WT: 1 ofis, 2 uzaktan, 3 hibrit


class PlanError(ValueError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def empty_plan() -> dict:
    return {"keywords": [], "places": [], "levels": [], "posted_within_days": None,
            "updated_at": None, "source": None, "stale": False}


def normalize(data: dict, source: str) -> dict:
    """Gelen planı doğrular ve temizler. Hata: PlanError (Türkçe mesaj)."""
    if not isinstance(data, dict):
        raise PlanError("Plan bir nesne olmalı.")
    kws_raw = data.get("keywords")
    if not isinstance(kws_raw, list) or not kws_raw:
        raise PlanError("En az bir anahtar kelime gerekli.")
    keywords: list[str] = []
    for k in kws_raw:
        if not isinstance(k, str) or not k.strip():
            raise PlanError("Anahtar kelime boş olamaz.")
        k = " ".join(k.split())
        if len(k) > MAX_KEYWORD_LEN:
            raise PlanError(f"Anahtar kelime en fazla {MAX_KEYWORD_LEN} karakter olabilir.")
        if k.lower() not in {x.lower() for x in keywords}:
            keywords.append(k)
    if len(keywords) > MAX_KEYWORDS:
        raise PlanError(f"En fazla {MAX_KEYWORDS} anahtar kelime olabilir.")
    places_raw = data.get("places") or []
    if not isinstance(places_raw, list):
        raise PlanError("Yerler bir liste olmalı.")
    places: list[dict] = []
    for p in places_raw:
        if not isinstance(p, dict):
            raise PlanError("Her yer {name, mode} biçiminde olmalı.")
        name = " ".join(str(p.get("name") or "").split())
        mode = p.get("mode", "any")
        if mode not in MODES:
            raise PlanError(f"Bilinmeyen çalışma biçimi: {mode}. Geçerli: office, remote, any.")
        if not name and mode != "remote":
            raise PlanError("Yer adı boş olamaz (yalnız uzaktan için boş bırakılabilir).")
        if len(name) > MAX_PLACE_LEN:
            raise PlanError(f"Yer adı en fazla {MAX_PLACE_LEN} karakter olabilir.")
        if (name.lower(), mode) not in {(x["name"].lower(), x["mode"]) for x in places}:
            places.append({"name": name, "mode": mode})
    if len(places) > MAX_PLACES:
        raise PlanError(f"En fazla {MAX_PLACES} yer olabilir.")
    levels_raw = data.get("levels") or []
    if not isinstance(levels_raw, list):
        raise PlanError("Seviyeler bir liste olmalı.")
    levels: list[str] = []
    for lv in levels_raw:
        if lv not in LEVELS:
            raise PlanError(f"Bilinmeyen seviye: {lv}. Geçerli: intern, entry, junior.")
        if lv not in levels:
            levels.append(lv)
    days = data.get("posted_within_days")
    if days is not None:
        if isinstance(days, bool) or not isinstance(days, int) or not 1 <= days <= MAX_DAYS:
            raise PlanError(f"Yayın süresi 1-{MAX_DAYS} gün arasında bir tam sayı olmalı.")
    if source not in SOURCES:
        raise PlanError("Bilinmeyen kaynak.")
    return {"keywords": keywords, "places": places, "levels": levels, "posted_within_days": days,
            "updated_at": _now(), "source": source, "stale": False}


def load_plan() -> dict | None:
    from app.platform.settings import get_setting

    v = get_setting(KEY, None)
    return v if isinstance(v, dict) and v.get("keywords") else None


def get_plan() -> dict:
    plan = load_plan()
    return {**empty_plan(), **plan} if plan else empty_plan()


def save_plan(data: dict, source: str) -> dict:
    from app.platform.settings import set_setting

    plan = normalize(data, source)
    set_setting(KEY, plan)
    return plan


def mark_stale() -> None:
    """Arama Profili kaydedilince çağrılır; plan yoksa bir şey yapmaz."""
    from app.platform.settings import set_setting

    plan = load_plan()
    if plan and not plan.get("stale"):
        set_setting(KEY, {**plan, "stale": True})


# --- Yapay zeka önerisi ---------------------------------------------------------------------------

SUGGEST_SCHEMA = {
    "type": "object",
    "properties": {
        "keywords": {"type": "array", "items": {"type": "string"}},
        "places": {"type": "array", "items": {
            "type": "object",
            "properties": {"name": {"type": "string"}, "mode": {"type": "string", "enum": list(MODES)}},
            "required": ["name", "mode"]}},
        "levels": {"type": "array", "items": {"type": "string", "enum": list(LEVELS)}},
        "posted_within_days": {"type": "integer"},
    },
    "required": ["keywords", "places", "levels", "posted_within_days"],
}

SUGGEST_SYSTEM = f"""Kullanıcının Arama Profili'ne bakarak LinkedIn ve Indeed iş araması için bir arama planı hazırla.
- keywords: en çok {MAX_KEYWORDS} kısa arama ifadesi (iş unvanı ya da teknoloji). Türkçe ve İngilizce karışık olabilir
  (ör. "backend developer", "yazılım geliştirici"). Profilde olmayan alan uydurma.
- places: en çok {MAX_PLACES} yer. name şehir ya da ülke adı; mode "office" (yerinde), "remote" (uzaktan; name ülke
  olabilir, örn. "Türkiye"), "any" (fark etmez).
- levels: "intern", "entry", "junior" arasından profile uyanlar.
- posted_within_days: 1-{MAX_DAYS} arası gün (yeni ilanlar için genelde 7).
Yalnızca JSON döndür."""


# Junior kaynakları: planın seviyelerinden biri bunlardaysa kaynak önerilir (Platformlar'da açılır).
JUNIOR_SOURCES = {
    "techcareer": ("intern", "entry", "junior"),
    "toptalent": ("intern", "entry", "junior"),
    "anbeankampus": ("intern", "entry"),
}


def suggested_sources(plan: dict) -> list[str]:
    """Planın seviyelerine uyan junior kaynak id'leri (seviye yoksa boş)."""
    levels = set(plan.get("levels") or [])
    return [sid for sid, lv in JUNIOR_SOURCES.items() if levels & set(lv)]


class NoProfile(Exception):
    pass


def _clip(data: dict) -> dict:
    """Sağlayıcının taşan listelerini sınırlara indirir, boş öğeleri atar."""
    kws = [k for k in (data.get("keywords") or []) if isinstance(k, str) and k.strip()][:MAX_KEYWORDS]
    places = [p for p in (data.get("places") or [])
              if isinstance(p, dict) and p.get("mode") in MODES
              and (str(p.get("name") or "").strip() or p.get("mode") == "remote")][:MAX_PLACES]
    levels = [lv for lv in (data.get("levels") or []) if lv in LEVELS]
    days = data.get("posted_within_days")
    if not isinstance(days, int) or isinstance(days, bool):
        days = None
    elif not 1 <= days <= MAX_DAYS:
        days = max(1, min(MAX_DAYS, days))
    return {"keywords": kws, "places": places, "levels": levels, "posted_within_days": days}


async def suggest(run_task=None) -> dict:
    """Arama Profili'nden plan önerir ve kaydeder. ProviderNotConfigured, NoProfile, PlanError fırlatabilir."""
    from app.ai.search_profile import get_profile

    if run_task is None:
        from app.ai.router import run_task
    text = (get_profile()["text"] or "").strip()
    if not text:
        raise NoProfile("Arama Profili boş; önce Ben > Arama Profili'ni doldur.")
    data = await run_task("evaluate", SUGGEST_SYSTEM,
                          "Arama Profili sistem mesajında. Buna göre arama planını JSON olarak ver.",
                          SUGGEST_SCHEMA, max_tokens=1024)
    if not isinstance(data, dict):
        raise PlanError("Yapay zeka geçerli bir plan döndürmedi.")
    plan = save_plan(_clip(data), "ai")
    return {**plan, "suggested_sources": suggested_sources(plan)}


# --- Telefon adresleri ----------------------------------------------------------------------------

def _pairs(keywords: list[str], places: list[dict]) -> list[tuple[str, dict]]:
    """(anahtar kelime, yer) çiftleri; sınır kesildiğinde her kelime ve yer temsil edilsin diye
    köşegen sırada."""
    places = places or [{"name": "", "mode": "any"}]
    k, n = len(keywords), len(places)
    order: list[tuple[int, int]] = []
    seen: set[tuple[int, int]] = set()
    t = offset = 0
    while len(order) < k * n:
        ij = (t % k, (t + offset) % n)
        if ij in seen:
            offset += 1
            continue
        seen.add(ij)
        order.append(ij)
        t += 1
    return [(keywords[i], places[j]) for i, j in order]


def ascii_fold(text: str) -> str:
    """Aksanlı harfleri ASCII'ye indirir (İ->I, ı->i, ş->s, ğ->g, ü->u, ö->o, ç->c)."""
    text = text.replace("İ", "I").replace("ı", "i")
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


# LinkedIn jobs-guest yalnız İngilizce bölge/ülke adlarını çözer ("Avrupa" -> ABD ilanları).
# Canlıda doğrulananlar: Europe, Germany, Turkey (Worldwide 429 verdi, doğrulanamadı: eklenmedi). (anahtar ASCII ve küçük harf).
LINKEDIN_PLACES = {
    "turkiye": "Turkey", "avrupa": "Europe", "almanya": "Germany", "hollanda": "Netherlands",
    "ingiltere": "United Kingdom", "birlesik krallik": "United Kingdom", "amerika": "United States",
    "abd": "United States", "kanada": "Canada", "fransa": "France", "ispanya": "Spain",
    "italya": "Italy", "polonya": "Poland", "isvec": "Sweden", "irlanda": "Ireland",
    "avusturya": "Austria", "isvicre": "Switzerland", "portekiz": "Portugal",
}


def linkedin_location(name: str) -> str:
    """LinkedIn jobs-guest Türkçe adları çözemiyor (İzmir -> ABD ilanları): ASCII'ye indirilir,
    bilinen Türkçe bölge/ülke adları İngilizceye çevrilir ("Türkiye" -> "Turkey")."""
    folded = ascii_fold(name).strip()
    return LINKEDIN_PLACES.get(" ".join(folded.casefold().split()), folded)


RECENT_DAYS = 1  # son tamamlanmış arama 24 saatten yeniyse pencere 1 gün
INDEED_FROMAGE = (1, 3, 7, 14)  # tr.indeed.com'un tarih süzgecindeki değerler


def window_days(plan: dict, recent: bool = False) -> int | None:
    """Yayın penceresi (gün): son arama 24 saatten yeniyse 1, değilse planın değeri."""
    return RECENT_DAYS if recent else plan.get("posted_within_days")


def indeed_fromage(days: int | None) -> int | None:
    """Pencereyi kapsayan en küçük desteklenen fromage; 14 günü aşarsa süzgeç yok."""
    if not days:
        return None
    return next((v for v in INDEED_FROMAGE if v >= int(days)), None)


def linkedin_url(keyword: str, place: dict, plan: dict, start: int = 0) -> str:
    params: list[tuple[str, str]] = [("keywords", keyword)]
    if place.get("name"):
        params.append(("location", linkedin_location(place["name"])))
    f_e = sorted({LINKEDIN_F_E[lv] for lv in plan.get("levels") or []})
    if f_e:
        params.append(("f_E", ",".join(f_e)))
    if place.get("mode") == "remote":
        params.append(("f_WT", LINKEDIN_REMOTE))
    if plan.get("posted_within_days"):
        params.append(("f_TPR", f"r{int(plan['posted_within_days']) * 86400}"))
    params.append(("start", str(start)))
    return LINKEDIN_LIST + "?" + urlencode(params, quote_via=quote)


_TR_NAMES = {"türkiye", "turkiye", "turkey", "türkei", "tr"}
_NON_TR = {"european union", "eu", "europe", "avrupa", "avrupa birliği", "emea", "worldwide", "global",
           "dünya", "anywhere", "usa", "us", "united states", "abd", "uk", "united kingdom",
           "germany", "almanya", "netherlands", "hollanda", "france", "fransa", "canada", "kanada",
           "remote", "uzaktan"}


def _indeed_place(place: dict) -> tuple[bool, str]:
    """(kullanılabilir mi, l değeri). tr.indeed.com yalnız Türkiye'deki yerler için anlamlı;
    Türkiye geneli ya da Türkiye uzaktan: l verilmez (ülke geneli)."""
    name = (place.get("name") or "").strip()
    low = name.casefold()
    if not name:
        return True, ""
    if low in _TR_NAMES:
        return True, ""
    if low in _NON_TR:
        return False, ""
    return True, name


def indeed_url(keyword: str, place: dict, days: int | None = None) -> str | None:
    # explvl/remotejob gerçek sayfada doğrulanamadı (sunucu IP'si engelli): kullanılmaz.
    # fromage (gün) Indeed'in tarih süzgeci; yalnız desteklenen değerler (INDEED_FROMAGE).
    ok, loc = _indeed_place(place)
    if not ok:
        return None
    params = [("q", keyword), ("sort", "date")]
    if loc and place.get("mode") != "remote":
        params.append(("l", loc))
    fromage = indeed_fromage(days)
    if fromage:
        params.append(("fromage", str(fromage)))
    return INDEED_BASE + "?" + urlencode(params, quote_via=quote)


def phone_urls(plan: dict, recent: bool = False) -> list[dict]:
    """`recent`: kullanıcının son tamamlanmış araması 24 saatten yeni; pencere 1 güne iner
    (LinkedIn f_TPR=r86400, Indeed fromage=1). Değilse planın posted_within_days değeri."""
    days = window_days(plan, recent)
    win = {**plan, "posted_within_days": days}
    pairs = _pairs(plan["keywords"], plan.get("places") or [])
    li = list(dict.fromkeys(linkedin_url(k, p, win) for k, p in pairs))[:LINKEDIN_MAX_URLS]
    ind = list(dict.fromkeys(u for u in (indeed_url(k, p, days) for k, p in pairs) if u))[:INDEED_MAX_URLS]
    out = []
    if li:
        out.append({"site": "linkedin", "urls": li, "max_per_url": LINKEDIN_PAGE_SIZE * LINKEDIN_PAGES,
                    "detail_url_template": LINKEDIN_DETAIL})
    if ind:
        out.append({"site": "indeed", "urls": ind, "max_per_url": 30})
    return out
