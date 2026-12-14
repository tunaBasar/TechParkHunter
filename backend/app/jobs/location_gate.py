"""Konum / ikamet / çalışma izni / saat dilimi şartı (yapay zekasız karar).

İlandaki şart üç yerden gelir, hepsi yeni bir yapay zeka çağrısı olmadan:
1. kod kalıpları: başlık, konum ve açıklamada "must be based in X", "X only", "right to work in X",
   "not able to sponsor", "within UTC-5..-8", Türkçe "X'te ikamet eden" vb.,
2. değerlendirme çağrısının mevcut JSON çıktısındaki `location_requirement`,
3. başvuru formunda motorun gördüğü "Are you currently living in X" gibi sorular
   (`ai_eval.form_location`, /fill/answers yolunda kaydedilir).

Kullanıcının ülkesi, çalışma izinleri ve taşınma isteği kendi verisinden gelir: Başvuran bilgileri
(`country`, `city`, `work_permit_countries`, `relocation_countries`) ve arama planı yerleri. Kodda
hiçbir kullanıcı ülkesi gömülü değil; aşağıdaki tablolar yalnız ad -> ülke kodu sözlüğüdür.

Karar: şart var ve kullanıcı karşılamıyorsa (taşınmaya da açık değilse) puan en çok GATE_CAP,
karar skip, Türkçe gerekçe ("İngiltere'de yaşama şartı"). Şart belirsizse puan düşmez, yalnız uyarı.
`regate(ev, job, user)` idempotenttir: ham puan/karar `location_gate` içinde saklanır, şart kalkınca
geri gelir. Mevcut ilanlar `regate_store` ile (sunucu açılışında ve betikle) yeniden hesaplanır.
"""

from __future__ import annotations

import logging
import re

logger = logging.getLogger(__name__)

GATE_CAP = 15

# --- Ülke / bölge sözlüğü ---------------------------------------------------------------------
# kod: (Türkçe ad, Türkçe bulunma hâli, UTC farkı (standart), [ASCII küçük harf takma adlar],
#       [büyük harf duyarlı kısaltmalar])
COUNTRIES: dict[str, tuple] = {
    "TR": ("Türkiye", "Türkiye'de", 3, ["turkey", "turkiye", "türkiye"], []),
    "GB": ("İngiltere", "İngiltere'de", 0, ["united kingdom", "great britain", "britain", "england",
                                           "scotland", "wales", "ingiltere", "birlesik krallik"],
           ["UK", "U.K.", "GB"]),
    "IE": ("İrlanda", "İrlanda'da", 0, ["ireland", "irlanda"], []),
    "US": ("ABD", "ABD'de", -6, ["united states of america", "united states", "america", "amerika",
                                 "amerika birlesik devletleri"], ["US", "U.S.", "USA", "U.S.A.", "ABD"]),
    "CA": ("Kanada", "Kanada'da", -6, ["canada", "kanada"], []),
    "MX": ("Meksika", "Meksika'da", -6, ["mexico", "meksika"], []),
    "BR": ("Brezilya", "Brezilya'da", -3, ["brazil", "brezilya"], []),
    "AR": ("Arjantin", "Arjantin'de", -3, ["argentina", "arjantin"], []),
    "CO": ("Kolombiya", "Kolombiya'da", -5, ["colombia", "kolombiya"], []),
    "DE": ("Almanya", "Almanya'da", 1, ["germany", "almanya", "deutschland"], []),
    "FR": ("Fransa", "Fransa'da", 1, ["france", "fransa"], []),
    "ES": ("İspanya", "İspanya'da", 1, ["spain", "ispanya"], []),
    "PT": ("Portekiz", "Portekiz'de", 0, ["portugal", "portekiz"], []),
    "IT": ("İtalya", "İtalya'da", 1, ["italy", "italya"], []),
    "NL": ("Hollanda", "Hollanda'da", 1, ["netherlands", "the netherlands", "holland", "hollanda"], []),
    "BE": ("Belçika", "Belçika'da", 1, ["belgium", "belcika"], []),
    "PL": ("Polonya", "Polonya'da", 1, ["poland", "polonya"], []),
    "SE": ("İsveç", "İsveç'te", 1, ["sweden", "isvec"], []),
    "NO": ("Norveç", "Norveç'te", 1, ["norway", "norvec"], []),
    "DK": ("Danimarka", "Danimarka'da", 1, ["denmark", "danimarka"], []),
    "FI": ("Finlandiya", "Finlandiya'da", 2, ["finland", "finlandiya"], []),
    "AT": ("Avusturya", "Avusturya'da", 1, ["austria", "avusturya"], []),
    "CH": ("İsviçre", "İsviçre'de", 1, ["switzerland", "isvicre"], []),
    "CZ": ("Çekya", "Çekya'da", 1, ["czech republic", "czechia", "cekya"], []),
    "RO": ("Romanya", "Romanya'da", 2, ["romania", "romanya"], []),
    "GR": ("Yunanistan", "Yunanistan'da", 2, ["greece", "yunanistan"], []),
    "UA": ("Ukrayna", "Ukrayna'da", 2, ["ukraine", "ukrayna"], []),
    "IL": ("İsrail", "İsrail'de", 2, ["israel", "israil"], []),
    "AE": ("BAE", "BAE'de", 4, ["united arab emirates", "uae", "dubai", "birlesik arap emirlikleri"], ["BAE"]),
    "IN": ("Hindistan", "Hindistan'da", 5, ["india", "hindistan"], []),
    "SG": ("Singapur", "Singapur'da", 8, ["singapore", "singapur"], []),
    "JP": ("Japonya", "Japonya'da", 9, ["japan", "japonya"], []),
    "PH": ("Filipinler", "Filipinler'de", 8, ["philippines", "filipinler"], []),
    "AU": ("Avustralya", "Avustralya'da", 10, ["australia", "avustralya"], []),
    "NZ": ("Yeni Zelanda", "Yeni Zelanda'da", 12, ["new zealand", "yeni zelanda"], []),
    "ZA": ("Güney Afrika", "Güney Afrika'da", 2, ["south africa", "guney afrika"], []),
    "NG": ("Nijerya", "Nijerya'da", 1, ["nigeria", "nijerya"], []),
    "KE": ("Kenya", "Kenya'da", 3, ["kenya"], []),
}
# Yalnız ülkeye çevirmek için büyük şehirler (kullanıcının şehri ya da plan yeri "İzmir" olabilir).
CITIES = {
    "istanbul": "TR", "ankara": "TR", "izmir": "TR", "bursa": "TR", "antalya": "TR", "kocaeli": "TR",
    "eskisehir": "TR", "konya": "TR", "adana": "TR", "kayseri": "TR", "gaziantep": "TR", "trabzon": "TR",
    "london": "GB", "londra": "GB", "manchester": "GB", "dublin": "IE", "berlin": "DE", "munich": "DE",
    "munih": "DE", "hamburg": "DE", "amsterdam": "NL", "paris": "FR", "madrid": "ES", "barcelona": "ES",
    "lisbon": "PT", "lizbon": "PT", "warsaw": "PL", "varsova": "PL", "stockholm": "SE", "vienna": "AT",
    "viyana": "AT", "zurich": "CH", "new york": "US", "san francisco": "US", "toronto": "CA",
}
_EU = {"DE", "FR", "ES", "PT", "IT", "NL", "BE", "PL", "SE", "DK", "FI", "AT", "CZ", "RO", "GR", "IE"}
_EUROPE = _EU | {"GB", "NO", "CH", "UA", "TR"}
_AMERICAS_N = {"US", "CA", "MX"}
_LATAM = {"MX", "BR", "AR", "CO"}
_APAC = {"IN", "SG", "JP", "PH", "AU", "NZ"}
_AFRICA = {"ZA", "NG", "KE"}
# bölge: (Türkçe ad, bulunma hâli, üye ülkeler, takma adlar, büyük harf duyarlı kısaltmalar)
REGIONS: dict[str, tuple] = {
    "EU": ("AB", "AB'de", _EU, ["european union", "avrupa birligi"], ["EU", "E.U.", "AB"]),
    "EUROPE": ("Avrupa", "Avrupa'da", _EUROPE, ["europe", "european", "avrupa"], []),
    "EMEA": ("EMEA", "EMEA bölgesinde", _EUROPE | _AFRICA | {"IL", "AE"}, ["emea"], []),
    "NA": ("Kuzey Amerika", "Kuzey Amerika'da", _AMERICAS_N, ["north america", "kuzey amerika"], []),
    "AMERICAS": ("Amerika kıtası", "Amerika kıtasında", _AMERICAS_N | _LATAM, ["americas"], []),
    "LATAM": ("Latin Amerika", "Latin Amerika'da", _LATAM, ["latin america", "latam", "south america"], []),
    "APAC": ("Asya-Pasifik", "Asya-Pasifik'te", _APAC, ["apac", "asia pacific", "asia-pacific"], []),
}
WORLDWIDE = ["worldwide", "anywhere", "global", "globally", "her yer", "heryer", "tum dunya", "dunya genelinde"]


def fold(text: str) -> str:
    from app.jobs.search_plan import ascii_fold

    return ascii_fold(text or "").replace("’", "'")


def _alias_rx() -> str:
    parts: list[tuple[str, bool]] = []
    for table in (COUNTRIES, REGIONS):
        for v in table.values():
            parts += [(fold(a), False) for a in v[3]] + [(fold(a), True) for a in v[4]]
    parts += [(c, False) for c in CITIES]
    parts.sort(key=lambda p: -len(p[0]))
    out = []
    for a, cs in parts:
        body = re.escape(a).replace(r"\ ", r"\s+")
        out.append(f"(?-i:{body})" if cs else body)
    # Türkçe ekler: İngiltere'de, Almanya'dan, Türkiye'deki
    return r"(?<![\w.])(?:" + "|".join(out) + r")(?:'?(?:de|da|te|ta|den|dan|ten|tan|deki|daki)\b)?(?![\w])"


_ALIAS = _alias_rx()
_ALIAS_RX = re.compile(_ALIAS, re.I)
_LIST = rf"(?:the\s+)?{_ALIAS}(?:\s*(?:,|/|&|\bor\b|\band\b|\bveya\b|\bya\s+da\b|\bve\b)\s*(?:the\s+)?{_ALIAS})*"


def _lookup(token: str) -> str | None:
    t = re.sub(r"'?(?:deki|daki|den|dan|ten|tan|de|da|te|ta)$", "", token.strip()) if "'" in token else token.strip()
    t = re.sub(r"\s+", " ", t)
    low = t.lower().strip(".")
    for code, v in list(COUNTRIES.items()) + list(REGIONS.items()):
        if low in {fold(a) for a in v[3]} or t in {fold(a) for a in v[4]} or t.rstrip(".") in {fold(a).rstrip(".") for a in v[4]}:
            return code
    if low in CITIES:
        return CITIES[low]
    if low in WORLDWIDE:
        return "WORLD"
    return None


def normalize_places(text: str) -> list[str]:
    """Serbest metindeki ülke/bölge/şehir adlarını kodlara çevirir (sırayla, tekrarsız)."""
    out: list[str] = []
    f = fold(text)
    if any(re.search(rf"(?<!\w){re.escape(w)}(?!\w)", f.lower()) for w in WORLDWIDE):
        out.append("WORLD")
    for m in _ALIAS_RX.finditer(f):
        c = _lookup(m.group(0))
        if c and c not in out:
            out.append(c)
    return out


def members(code: str) -> set[str] | None:
    """Bölge kodunun üye ülkeleri; WORLD için None (her ülke)."""
    if code == "WORLD":
        return None
    if code in REGIONS:
        return set(REGIONS[code][2])
    return {code}


def place_name(codes: list[str], locative: bool = True) -> str:
    names = [(COUNTRIES.get(c) or REGIONS.get(c) or (c, c))[1 if locative else 0] for c in codes if c != "WORLD"]
    if not names:
        return ""
    plain = [(COUNTRIES.get(c) or REGIONS.get(c) or (c, c))[0] for c in codes if c != "WORLD"]
    return names[0] if len(names) == 1 else ", ".join(plain[:-1]) + " veya " + names[-1]


# --- Kalıplar ---------------------------------------------------------------------------------
_WHO = r"(?:candidates?|applicants?|you|employees?|team members?|hires?|individuals?|people|talent)"
_STAY = r"(?:be\s+)?(?:currently\s+)?(?:based|located|living|residing|reside|live|resident|domiciled)"
_RES_PATTERNS = [
    rf"\b(?:must|should|need\s+to|needs\s+to|required\s+to|have\s+to|has\s+to)\s+(?:currently\s+)?{_STAY}\s+(?:in|within)\s+(?P<r>{_LIST})",
    rf"\b{_WHO}\s+(?:currently\s+)?(?:based|located|living|residing)\s+(?:in|within)\s+(?P<r>{_LIST})\s+only\b",
    rf"\bopen\s+(?:only\s+)?to\s+(?:{_WHO}|residents)\s+(?:who\s+(?:are|live)\s+)?(?:currently\s+)?(?:based|located|living|residing|of)?\s*(?:in|within)?\s*(?P<r>{_LIST})",
    rf"\bonly\s+(?:accepting|considering|hiring)\s+(?:{_WHO}\s+)?(?:from|in|based\s+in|located\s+in)\s+(?P<r>{_LIST})",
    rf"\b(?:residents?|citizens?)\s+of\s+(?P<r>{_LIST})(?:\s+only)?\b",
    rf"(?P<r>{_LIST})\s*[-(]?\s*(?:based\s+)?(?:residents?|citizens?)\s+only\b",
    rf"(?P<r>{_LIST})[\s-]+based\s+{_WHO}\s+only\b",
    rf"(?P<r>{_LIST})\s*[-–(]?\s*only\b",
    rf"\b(?:remote|uzaktan)\s*[-–(:]\s*(?P<r>{_LIST})\s*\)?\s*only\b",
    rf"\bdo\s+you\s+(?:currently\s+)?(?:live|reside)\s+in\s+(?P<r>{_LIST})",
    rf"\bare\s+you\s+(?:currently\s+)?(?:living|located|based|residing)\s+in\s+(?P<r>{_LIST})",
    # Türkçe: "İngiltere'de ikamet eden / yaşayan / yerleşik adaylar", "yalnızca Almanya'da yaşayan"
    rf"(?P<r>{_LIST})\s+(?:ikamet\s+eden|ikamet\s+ediyor|yasayan|yasiyor|yerlesik|bulunan)\b",
    rf"(?P<r>{_LIST})\s+(?:ikamet|yasama)\s+(?:sarti|zorunlulugu|zorunlu)",
]
# "Fully remote within the UK", "Remote - UK", "UK-based remote", "UK remote", "anywhere in the UK" ...
# Konum alanı "Anywhere" dese bile açıklamadaki bu kesin şart önceliklidir (WORLD zaten şart sayılmaz).
_LOC_PATTERNS = [
    rf"\b(?:fully\s+|100%\s+|100\s+percent\s+)?remote(?:ly)?\s+(?:with)?in\s+(?:the\s+)?(?P<r>{_LIST})",
    rf"\b(?:fully\s+)?remote(?:ly)?\s+across\s+(?:the\s+)?(?P<r>{_LIST})",
    rf"\bremote[ \t,:(–-]+(?P<r>{_LIST})(?:\s+only)?\b",
    rf"(?<![\w-])(?P<r>{_LIST})[ \t]*-[ \t]*based\s+(?:fully\s+)?(?:remote\b|{_WHO}\b|roles?\b|positions?\b|only\b)",
    rf"\b(?:work(?:ing)?|hir(?:e|ing)|recruit(?:ing)?|candidates?|applicants?|employees?|based|located|residents?|reside)\s+(?:remotely\s+)?within\s+(?:the\s+)?(?P<r>{_LIST})",
    rf"\banywhere\s+in\s+(?:the\s+)?(?P<r>{_LIST})",
    rf"(?<![\w-])(?P<r>{_LIST})[ \t]+remote\b(?!\s*[-]?\s*friendly)",
    rf"(?P<r>{_LIST})\s+icinden\s+uzaktan",
    rf"(?P<r>{_LIST})\s+(?:'?de\s+)?ikamet\b",
]
_HQ_BEFORE = re.compile(r"(?:headquarters?|hq|head\s+office|merkez(?:i)?)\s*[:\-–]?\s*$", re.I)
_PERMIT_PATTERNS = [
    rf"\b(?:right|eligib\w*|authori[sz]ed|authori[sz]ation|permit(?:ted)?|legally\s+able|legally\s+authori[sz]ed)\s+(?:to\s+)?(?:work|employment)\s+(?:in|within|for)\s+(?P<r>{_LIST})",
    rf"\bwork\s+(?:permit|authori[sz]ation|visa)\s+(?:in|for)\s+(?P<r>{_LIST})",
    rf"(?P<r>{_LIST})\s+(?:work\s+authori[sz]ation|work\s+permit|citizenship|green\s+card)\s+(?:is\s+)?(?:required|needed|mandatory)",
    rf"(?P<r>{_LIST})\s+calisma\s+izni",
    rf"(?P<r>{_LIST})\s+(?:vatandasi|vatandasligi)\s+(?:olmak|olan|sart)",
]
_SPONSOR_RX = re.compile(
    r"\b(?:(?:not|unable|cannot|can't|can\s+not|won't|will\s+not|do\s+not|don't|does\s+not|doesn't|are\s+not\s+able\s+to|is\s+not\s+able\s+to|no)\s+"
    r"(?:able\s+to\s+)?(?:provide\s+|offer\s+|support\s+)?(?:visa\s+|work\s+visa\s+|immigration\s+)?sponsor(?:ship|s)?\b"
    r"|without\s+(?:the\s+need\s+for\s+)?(?:visa\s+)?sponsorship"
    r"|vize\s+sponsorlugu\s+(?:saglanmamaktadir|saglanmaz|sunulmamaktadir|yok|verilmemektedir))", re.I)
_TZ_NAMES = {"utc": 0, "gmt": 0, "bst": 1, "wet": 0, "cet": 1, "cest": 2, "eet": 2, "trt": 3, "ist": 5.5,
             "est": -5, "edt": -4, "et": -5, "cst": -6, "ct": -6, "mst": -7, "mt": -7, "pst": -8,
             "pdt": -7, "pt": -8, "aest": 10, "sgt": 8, "jst": 9}
_TZ_NAME = r"(?:" + "|".join(sorted(_TZ_NAMES, key=len, reverse=True)) + r")"
_OFF = r"[+\-−–]?\s*\d{1,2}(?::?\d{2})?"
_TZ_RANGE_RX = re.compile(
    rf"\b(?:utc|gmt)\s*(?P<a>{_OFF})\s*(?:to|-|–|—|\.\.|and|through|ile)\s*(?:utc|gmt)?\s*(?P<b>{_OFF})\b", re.I)
_TZ_WITHIN_RX = re.compile(
    rf"\bwithin\s+(?P<h>\d{{1,2}})\s+hours?\s+(?:of\s+)?(?P<z>{_TZ_NAME}|(?:utc|gmt)\s*{_OFF})\b", re.I)
_TZ_OVERLAP_RX = re.compile(
    rf"\b(?:(?:in|on|during|overlap\s+with|work)\s+)(?P<z>{_TZ_NAME})(?:\s+time)?\s*(?:zone|hours|business\s+hours|working\s+hours)\b"
    rf"|\b(?P<z2>{_TZ_NAME})\s*(?:\(|/)?\s*(?:time\s*zone|timezone|business\s+hours|working\s+hours)\b", re.I)
# Belirsiz: kalıba benziyor ama yer adı tanınmadı.
_VAGUE_RX = re.compile(
    rf"\b(?:must|should|need\s+to|required\s+to)\s+(?:currently\s+)?{_STAY}\s+(?:in|within)\s+(?:the\s+)?(?P<x>[A-Za-z][\w .-]{{2,40}})"
    rf"|\b(?:right|eligib\w*|authori[sz]ed)\s+to\s+work\s+in\s+(?:the\s+)?(?P<y>[A-Za-z][\w .-]{{2,40}})"
    rf"|\b(?:time\s*zone|saat\s+dilimi)\s+(?:requirement|overlap|sarti|uyumu)", re.I)
_LOOKUP_CHARS = 8000


def _codes(text: str) -> list[str]:
    out: list[str] = []
    for m in _ALIAS_RX.finditer(text):
        c = _lookup(m.group(0))
        if c and c not in out:
            out.append(c)
    return out


def _off(s: str) -> float | None:
    s = s.replace("−", "-").replace("–", "-").replace(" ", "")
    m = re.fullmatch(r"([+-]?)(\d{1,2})(?::?(\d{2}))?", s)
    if not m:
        return None
    v = int(m.group(2)) + (int(m.group(3) or 0) / 60)
    return -v if m.group(1) == "-" else v


def _zone_off(z: str) -> float | None:
    z = z.strip().lower()
    if z in _TZ_NAMES:
        return _TZ_NAMES[z]
    m = re.match(r"(?:utc|gmt)\s*(.*)$", z)
    return _off(m.group(1)) if m and m.group(1) else (0 if m else None)


def _snip(text: str, m) -> str:
    return re.sub(r"\s+", " ", text[m.start():m.end()]).strip()[:120]


def parse_timezone(text: str) -> dict | None:
    """Saat dilimi şartı: {lo, hi, text}; tanınmazsa None."""
    f = fold(text)
    m = _TZ_RANGE_RX.search(f)
    if m:
        a, b = _off(m.group("a")), _off(m.group("b"))
        if a is not None and b is not None:
            # "UTC-5 to -8" gibi işaretsiz ikinci uç ilkinin işaretini alır
            if not re.match(r"\s*[+\-−–]", m.group("b")) and a < 0:
                b = -abs(b)
            return {"lo": min(a, b), "hi": max(a, b), "text": _snip(f, m)}
    m = _TZ_WITHIN_RX.search(f)
    if m:
        z = _zone_off(m.group("z"))
        if z is not None:
            h = int(m.group("h"))
            return {"lo": z - h, "hi": z + h, "text": _snip(f, m)}
    m = _TZ_OVERLAP_RX.search(f)
    if m:
        z = _zone_off(m.group("z") or m.group("z2"))
        if z is not None:
            return {"lo": z - 2, "hi": z + 2, "text": _snip(f, m)}
    return None


def extract(job) -> list[dict]:
    """İlan metnindeki şartlar: [{kind: residence|work_permit|timezone|sponsor|vague, regions, ...}]."""
    title = getattr(job, "title", "") or ""
    location = getattr(job, "location", "") or ""
    desc = (getattr(job, "description", "") or "")[:_LOOKUP_CHARS]
    text = fold("\n".join((title, location, desc)))
    reqs: list[dict] = []

    def add(kind: str, regions: list[str], m, **extra) -> None:
        regions = [r for r in regions if r != "WORLD"]
        for r in reqs:
            if r["kind"] == kind and r.get("regions") == regions:
                return
        reqs.append({"kind": kind, "regions": regions, "text": _snip(text, m) if m else "", "source": "text", **extra})

    for pat in _RES_PATTERNS:
        for m in re.finditer(pat, text, re.I):
            regs = _codes(m.group("r"))
            if regs and "WORLD" not in regs:
                add("residence", regs, m)
    for pat in _LOC_PATTERNS:
        for m in re.finditer(pat, text, re.I):
            regs = [c for c in _codes(m.group("r")) if c != "WORLD"]
            if not regs:
                continue
            if _HQ_BEFORE.search(text[max(0, m.start() - 24):m.start()]):
                add("vague", [], m, hq=True)  # merkez adı tek başına şart değil, yalnız uyarı
                continue
            add("residence", regs, m)
    for pat in _PERMIT_PATTERNS:
        for m in re.finditer(pat, text, re.I):
            regs = _codes(m.group("r"))
            if regs:
                add("work_permit", regs, m)
    m = _SPONSOR_RX.search(text)
    if m:
        add("sponsor", [], m)
    tz = parse_timezone(text)
    if tz:
        reqs.append({"kind": "timezone", "regions": [], "lo": tz["lo"], "hi": tz["hi"], "text": tz["text"], "source": "text"})
    if not reqs or all(r["kind"] in ("sponsor", "vague") for r in reqs):
        m = _VAGUE_RX.search(text)
        if m and not _codes(m.group(0)):
            add("vague", [], m)
    return reqs


# --- Yapay zeka çıktısı ve form sinyalleri -----------------------------------------------------

def clean_ai_requirement(v) -> dict | None:
    """Değerlendirme JSON'undaki `location_requirement`ı temizler."""
    if not isinstance(v, dict):
        return None
    regions = [str(x)[:60] for x in (v.get("regions") or []) if isinstance(x, (str, int))][:8]
    tz = v.get("timezone")
    out = {"regions": regions, "residence": bool(v.get("residence")), "work_permit": bool(v.get("work_permit")),
           "timezone": str(tz)[:60] if isinstance(tz, str) and tz.strip() else None}
    return out if (regions or out["timezone"]) and (out["residence"] or out["work_permit"] or out["timezone"]) else None


def ai_requirements(req: dict | None) -> list[dict]:
    if not req:
        return []
    codes: list[str] = []
    for r in req.get("regions") or []:
        for c in normalize_places(r):
            if c not in codes:
                codes.append(c)
    codes = [c for c in codes if c != "WORLD"]
    out = []
    text = ", ".join(req.get("regions") or [])
    if req.get("residence"):
        out.append({"kind": "residence" if codes else "vague", "regions": codes, "text": text, "source": "ai"})
    if req.get("work_permit"):
        out.append({"kind": "work_permit" if codes else "vague", "regions": codes, "text": text, "source": "ai"})
    if req.get("timezone"):
        tz = parse_timezone(req["timezone"])
        out.append({"kind": "timezone", "regions": [], "lo": tz["lo"], "hi": tz["hi"], "text": req["timezone"], "source": "ai"}
                   if tz else {"kind": "vague", "regions": [], "text": req["timezone"], "source": "ai"})
    return out


_FORM_RES = re.compile(
    rf"\b(?:are\s+you|do\s+you|will\s+you\s+be|is\s+your)\s+(?:currently\s+)?(?:living|located|based|residing|reside|live|resident|primary\s+residence)\s+(?:in|within)\s+(?P<r>{_LIST})"
    rf"|(?P<r2>{_LIST})\s+(?:ikamet\s+ediyor\s+musun|yasiyor\s+musun(?:uz)?|ikamet\s+ediyor\s+musunuz)", re.I)
_FORM_PERMIT = re.compile(
    rf"\b(?:authori[sz]ed|eligible|legally\s+(?:able|authori[sz]ed)|right)\s+to\s+work\s+(?:in|within|for)\s+(?P<r>{_LIST})"
    rf"|(?P<r2>{_LIST})\s+calisma\s+izn", re.I)


def form_signals(questions: list[dict]) -> list[dict]:
    """Başvuru formu sorularından konum/izin sinyalleri (yalnız soru etiketi; cevap tutulmaz)."""
    out: list[dict] = []
    for q in questions or []:
        label = fold(str(q.get("label") or ""))[:400]
        for kind, rx in (("residence", _FORM_RES), ("work_permit", _FORM_PERMIT)):
            m = rx.search(label)
            if not m:
                continue
            regs = [c for c in _codes(m.group("r") or m.group("r2") or "") if c != "WORLD"]
            if regs and not any(s["kind"] == kind and s["regions"] == regs for s in out):
                out.append({"kind": kind, "regions": regs, "text": re.sub(r"\s+", " ", label)[:160], "source": "form"})
    return out


# --- Kullanıcı bağlamı ------------------------------------------------------------------------

def user_context() -> dict:
    """Bağlamdaki kullanıcının ülkesi/izinleri/taşınma isteği (yalnız kendi verisinden)."""
    applicant: dict = {}
    plan: dict = {}
    try:
        from app.apply.applicant import get_applicant
        applicant = get_applicant()
    except Exception:  # noqa: BLE001
        logger.debug("Başvuran bilgileri okunamadı", exc_info=True)
    try:
        from app.jobs.search_plan import load_plan
        plan = load_plan() or {}
    except Exception:  # noqa: BLE001
        logger.debug("Arama planı okunamadı", exc_info=True)
    return build_context(applicant, plan)


def build_context(applicant: dict | None, plan: dict | None) -> dict:
    a = applicant or {}
    home = [c for c in normalize_places(a.get("country") or "") if c in COUNTRIES]
    if not home:
        home = [c for c in normalize_places(a.get("city") or "") if c in COUNTRIES][:1]
    plan_codes: list[str] = []
    office: list[str] = []
    for p in (plan or {}).get("places") or []:
        codes = [c for c in normalize_places(p.get("name") or "") if c in COUNTRIES]
        plan_codes += codes
        if p.get("mode") in ("office", "any"):
            office += codes
    if not home and plan_codes:
        home = plan_codes[:1]  # ülke yazılmamışsa arama planındaki ilk yer
    permits = [c for c in normalize_places(a.get("work_permit_countries") or "") if c != "WORLD"]
    reloc_raw = normalize_places(a.get("relocation_countries") or "")
    return {"home": home, "permits": sorted(set(home) | set(permits)),
            "relocation": "WORLD" if "WORLD" in reloc_raw else sorted((set(reloc_raw) | set(office)) - set(home)),
            "offset": COUNTRIES[home[0]][2] if home else None}


def _covers(user_codes, req_regions: list[str]) -> bool:
    if user_codes == "WORLD":
        return True
    for r in req_regions:
        mem = members(r)
        if mem is None or set(user_codes) & mem:
            return True
        if set(user_codes) & ({r} if r in REGIONS else set()):
            return True
    return False


def _region_of_location(job) -> list[str]:
    return [c for c in normalize_places(getattr(job, "location", "") or "") if c in COUNTRIES][:1]


def judge(reqs: list[dict], ctx: dict, job=None) -> dict:
    """Şartları kullanıcıyla karşılaştırır: {status: ok|blocked|warn|none, reason, warnings, requirement}."""
    blocked: list[str] = []
    warns: list[str] = []
    seen = set()
    for r in reqs:
        kind, regs = r["kind"], r.get("regions") or []
        if kind in ("residence", "work_permit") and ctx.get("home"):
            have = ctx["home"] if kind == "residence" else ctx["permits"]
            label = f"{place_name(regs)} " + ("yaşama şartı" if kind == "residence" else "çalışma izni şartı")
            if _covers(have, regs) or label in seen:
                continue
            seen.add(label)
            if _covers(ctx.get("relocation") or [], regs):
                warns.append(f"{label} (taşınmaya açıksın)")
            else:
                blocked.append(label)
        elif kind in ("residence", "work_permit"):
            warns.append(f"{place_name(regs)} {'yaşama' if kind == 'residence' else 'çalışma izni'} şartı; "
                         "Başvuran bilgilerinde ülke yok")
        elif kind == "sponsor":
            country = _region_of_location(job) if job is not None else []
            if country and ctx.get("home") and not _covers(ctx["permits"], country):
                label = f"{place_name(country)} çalışma izni şartı, vize sponsorluğu yok"
                if _covers(ctx.get("relocation") or [], country):
                    warns.append(label + " (taşınmaya açıksın)")
                else:
                    blocked.append(label)
            elif not country:
                warns.append("Vize sponsorluğu yok, ülke belirsiz")
        elif kind == "timezone":
            off = ctx.get("offset")
            span = f"UTC{r['lo']:+g}..{r['hi']:+g}"
            if off is None:
                warns.append(f"Saat dilimi şartı {span}; ülken bilinmiyor")
            elif not (r["lo"] - 1 <= off <= r["hi"] + 1):  # 1 saat tolerans
                blocked.append(f"Saat dilimi şartı {span}")
        elif kind == "vague":
            warns.append(f"Konum şartı belirsiz: {r.get('text', '')[:80]}".rstrip(": "))
    status = "blocked" if blocked else ("warn" if warns else ("ok" if reqs else "none"))
    return {"status": status, "reason": "; ".join(dict.fromkeys(blocked)),
            "warnings": list(dict.fromkeys(warns))[:4]}


def all_requirements(job, ev: dict | None = None) -> list[dict]:
    ev = ev if ev is not None else (getattr(job, "ai_eval", None) or {})
    return extract(job) + ai_requirements(ev.get("location_requirement")) + list(ev.get("form_location") or [])


# --- ai_eval'e uygulama (idempotent) ----------------------------------------------------------

def _raw(ev: dict) -> tuple:
    g = ev.get("location_gate") or {}
    if "raw_score" in g:
        return g.get("raw_score"), g.get("raw_decision"), g.get("raw_reason", ev.get("reason", ""))
    return ev.get("score"), ev.get("decision"), ev.get("reason", "")


def regate(ev: dict, job, ctx: dict | None = None) -> dict:
    """ai_eval'e konum kararını uygular; yeni sözlük döner. Ön süzgeç ve kararsız kayıtlar aynen."""
    if not ev or not ev.get("decision") or ev.get("by") == "prefilter" or ev.get("prefilter"):
        return ev
    ctx = ctx if ctx is not None else user_context()
    out = dict(ev)
    raw_score, raw_decision, raw_reason = _raw(ev)
    old = ev.get("location_gate") or {}
    notes = [n for n in out.get("notes") or [] if n not in (old.get("lines") or [])]
    reqs = all_requirements(job, ev)
    verdict = judge(reqs, ctx, job)
    out["score"], out["decision"], out["reason"] = raw_score, raw_decision, raw_reason
    out.pop("gate_reason", None)
    lines: list[str] = []
    if verdict["status"] == "blocked":
        if isinstance(raw_score, (int, float)):
            out["score"] = min(int(raw_score), GATE_CAP)
        out["decision"] = "skip"
        out["reason"] = out["gate_reason"] = verdict["reason"]
        lines.append(verdict["reason"])
    lines += [f"Uyarı: {w}" for w in verdict["warnings"]]
    out["notes"] = lines + notes
    if reqs or old:
        out["location_gate"] = {"status": verdict["status"], "reason": verdict["reason"],
                                "warnings": verdict["warnings"], "lines": lines,
                                "requirements": [{k: v for k, v in r.items() if k != "text"} | {"text": r.get("text", "")[:120]}
                                                 for r in reqs][:8],
                                "raw_score": raw_score, "raw_decision": raw_decision, "raw_reason": raw_reason}
        if not reqs:
            out.pop("location_gate", None)
    return out


async def record_form_signals(job, questions: list[dict], store) -> bool:
    """Form sorularındaki sinyalleri ilan kaydına (`ai_eval.form_location`) yazar ve kararı yeniler."""
    if job is None:
        return False
    sig = form_signals(questions)
    ev = dict(job.ai_eval or {})
    known = list(ev.get("form_location") or [])
    new = [s for s in sig if not any(k["kind"] == s["kind"] and k["regions"] == s["regions"] for k in known)]
    if not new:
        return False
    ev["form_location"] = (known + new)[:8]
    ev = regate(ev, job)
    await store.update(job.id, {"ai_eval": ev})
    return True


async def regate_store(store, ctx: dict | None = None) -> dict:
    """Kayıtlı bütün değerlendirilmiş ilanlara kararı yeniden uygular (yapay zekasız)."""
    ctx = ctx if ctx is not None else user_context()
    jobs, _ = await store.list(limit=100000)
    stats = {"checked": 0, "changed": 0, "blocked": 0, "warn": 0}
    for j in jobs:
        ev = j.ai_eval or {}
        if not ev.get("decision") or ev.get("by") == "prefilter" or ev.get("prefilter"):
            continue
        stats["checked"] += 1
        new = regate(ev, j, ctx)
        st = (new.get("location_gate") or {}).get("status")
        if st in ("blocked", "warn"):
            stats[st] += 1
        if new != ev:
            await store.update(j.id, {"ai_eval": new})
            stats["changed"] += 1
    return stats


async def regate_current_user() -> dict:
    """Sunucu açılışı ve Başvuran bilgileri/arama planı değişince: bağlamdaki kullanıcı."""
    from app.jobs.models import JobStore
    from app.platform.db import default_db_path

    try:  # gizli (kapalı kaynak) ilanlar dahil hepsi: kaynak açılınca doğru puanla dönsünler
        store = JobStore(default_db_path())
        await store.init()
        return await regate_store(store)
    except Exception:  # noqa: BLE001  açılışı durdurmaz
        logger.exception("Konum şartı geri dönük uygulanamadı")
        return {}
