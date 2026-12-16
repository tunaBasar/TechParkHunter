"""Kural tabanlı ATS motoru.

Gerçek ATS sistemleri (Workday, Greenhouse, Lever, Kariyer.net vb.) özgeçmişi
düz metne çevirip ilandaki anahtar kelimelerle karşılaştırır, ardından eleyici
sorulara bakar. Bu modül aynı mantığı yapay zekasız ve tekrarlanabilir şekilde
uygular:

1. İlandaki becerileri `skills.yaml` sözlüğüyle çıkarır; "Aranan nitelikler"
   ile "Tercih sebebi" bölümlerini ayırır.
2. CV metninin bu becerileri ne kadar kapsadığını hesaplar (ATS'nin gördüğü).
3. Adayın envanterinde olup CV metninde geçmeyen becerileri "ilana özel CV'ye
   eklenebilir" olarak, hiç olmayanları "gerçek eksik" olarak ayırır.
4. Bilgi sinyalleri: deneyim yılı, unvan kıdemi, başka dil şartı, ikamet şartı,
   konum. Sinyaller puanı değiştirmez ve ilanı elemez; kişiye özel karar
   Arama Profiline göre yapay zeka değerlendirmesinde verilir.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path

import yaml

SKILLS_PATH = Path(__file__).parent / "skills.yaml"

_TR_FOLD = str.maketrans({"İ": "i", "I": "ı"})
_ASCII_FOLD = str.maketrans({"ç": "c", "ğ": "g", "ı": "i", "ö": "o", "ş": "s", "ü": "u", "â": "a",
                             "î": "i", "û": "u", "é": "e", "è": "e", "á": "a", "à": "a", "ó": "o",
                             "í": "i", "ú": "u", "ä": "a", "ë": "e", "ï": "i", "ñ": "n"})


def fold(text: str) -> str:
    """Türkçe uyumlu küçük harf + aksan/şapka kaldırma (ı→i, ş→s, â→a).
    Uzunluğu korur; eşleşme konumları orijinal metne uygulanabilir."""
    text = (text or "").translate(_TR_FOLD).lower().translate(_ASCII_FOLD)
    if text.isascii():
        return text
    return _NON_ASCII.sub(_strip_accent, text)


_NON_ASCII = re.compile(r"[^\x00-\x7f]")


def _strip_accent(m: re.Match) -> str:
    ch = m.group(0)
    base = "".join(c for c in unicodedata.normalize("NFKD", ch) if not unicodedata.combining(c))
    return base[:1] or ch


def _alias_pattern(alias: str, case_sensitive: bool) -> str:
    body = re.escape(alias if case_sensitive else fold(alias))
    body = body.replace(r"\ ", r"[\s\-_/]*")
    left = r"(?<![A-Za-z0-9])" if alias[:1].isalnum() else ""
    right = r"(?![A-Za-z0-9+#])" if alias[-1:].isalnum() else r"(?![A-Za-z0-9])"
    if case_sensitive and alias in ("Go", "GO"):
        # "Go live", "go-to-market", "Go ahead" gibi ifadeler Go dili değildir.
        right += r"(?![\s\-]+(?:to|live|ahead|beyond|through|over)\b)"
    return left + body + right


def _combine(patterns: list[str]) -> tuple[re.Pattern, ...]:
    # Tüm yazımlar tek bir alternation'da: beceri başına tek tarama (hız için).
    return (re.compile("|".join(f"(?:{p})" for p in patterns)),) if patterns else ()


@dataclass(frozen=True)
class Skill:
    key: str
    label: str
    weight: float
    implies: tuple[str, ...]
    patterns: tuple[re.Pattern, ...]
    cs_patterns: tuple[re.Pattern, ...]
    # Regex'ten önce hızlı ön eleme: metinde bu parçalardan biri yoksa beceri yok.
    anchors: tuple[str, ...] = ()
    cs_anchors: tuple[str, ...] = ()


def _anchor(alias: str, case_sensitive: bool) -> str:
    text = alias if case_sensitive else fold(alias)
    return re.split(r"[\s]", text, maxsplit=1)[0]


@lru_cache
def load_skills() -> dict[str, Skill]:
    raw = yaml.safe_load(SKILLS_PATH.read_text(encoding="utf-8"))
    skills = {}
    for key, spec in raw.items():
        skills[key] = Skill(
            key=key,
            label=spec.get("label", key),
            weight=float(spec.get("weight", 1)),
            implies=tuple(spec.get("implies", [])),
            patterns=_combine([_alias_pattern(a, False)
                               for a in sorted(spec.get("aliases", []), key=len, reverse=True)]),
            cs_patterns=_combine([_alias_pattern(a, True)
                                  for a in sorted(spec.get("cs", []), key=len, reverse=True)]),
            anchors=tuple({_anchor(a, False) for a in spec.get("aliases", [])}),
            cs_anchors=tuple({_anchor(a, True) for a in spec.get("cs", [])}),
        )
    return skills


def _find(skill: Skill, text: str, folded: str) -> list[tuple[int, int]]:
    """Becerinin metindeki (başlangıç, bitiş) konumları. fold() Türkçe
    karakterlerde uzunluğu koruduğu için konumlar orijinal metne de uyar."""
    hits = []
    if skill.patterns and any(a in folded for a in skill.anchors):
        hits += [m.span() for p in skill.patterns for m in p.finditer(folded)]
    if skill.cs_patterns and any(a in text for a in skill.cs_anchors):
        hits += [m.span() for p in skill.cs_patterns for m in p.finditer(text)]
    return sorted(set(hits))


@lru_cache(maxsize=4096)
def analyze(text: str) -> dict[str, tuple[tuple[int, int], ...]]:
    """Metindeki her becerinin konumları: {beceri: ((baş, son), ...)}.
    Aynı metin için tek tarama yapılır ve önbelleğe alınır (puanlama, ilana
    özel CV ve yazım tespiti hepsi bunu kullanır)."""
    folded = fold(text)
    out = {}
    for key, skill in load_skills().items():
        spans = _find(skill, text, folded)
        if spans:
            out[key] = tuple(spans)
    return out


def extract_skills(text: str, implied: bool = True) -> set[str]:
    """Metinde geçen kanonik beceriler (`implied` ise kapsananlar dahil)."""
    found = set(analyze(text or ""))
    return expand_implied(found) if implied else found


def specific_skills(text: str) -> set[str]:
    """Metnin en özgül becerileri: başka bir bulunan becerinin kapsadığı
    genel beceriler atılır ("MSSQL" -> {mssql}, "Spring Data JPA" -> {jpa})."""
    return set(_specific_cached(text or ""))


@lru_cache(maxsize=4096)
def _specific_cached(text: str) -> frozenset[str]:
    direct = extract_skills(text, implied=False)
    skills = load_skills()
    covered = {i for k in direct for i in skills[k].implies}
    out = direct - covered
    if len(out) > 1:
        out -= {"spring", "sql", "cloud", "caching"}
    return frozenset(out)


def surface_forms(text: str) -> dict[str, str]:
    """Her beceri için metnin kullandığı ilk yazım (ör. 'Golang', 'Postgres')."""
    return {key: text[spans[0][0]:spans[0][1]] for key, spans in analyze(text or "").items()}


def expand_implied(skill_keys: set[str]) -> set[str]:
    skills = load_skills()
    out = set(skill_keys)
    stack = list(skill_keys)
    while stack:
        for implied in skills[stack.pop()].implies:
            if implied not in out:
                out.add(implied)
                stack.append(implied)
    return out


# --- İlan bölümleri -----------------------------------------------------

_PREFERRED_HEADERS = re.compile(
    r"(nice to have|nice-to-have|preferred|bonus|plus|a plus|would be great|"
    r"good to have|tercih sebebi|tercihen|arti|avantaj|olursa)", re.I)
_REQUIRED_HEADERS = re.compile(
    r"(requirements|qualifications|must have|must-have|what you (?:will )?need|"
    r"what we(?:'re| are) looking for|you have|aranan nitelikler|genel nitelikler|"
    r"gereksinimler|beklentilerimiz|aradigimiz|is tanimi|responsibilities|"
    r"sorumluluklar|about you|who you are)", re.I)


_INLINE_PREF = re.compile(r"\b(is a plus|are a plus|nice to have|nice-to-have|bonus|tercih sebebi|"
                         r"tercih edilir|arti olarak|avantaj)\b")
# "Nice to have: Kafka, Kubernetes" / "Tercihen: Docker": başlık ve içerik aynı satırda.
_INLINE_PREF_LEAD = re.compile(
    r"^\W*(nice to have|nice-to-have|preferred(?: qualifications| skills)?|bonus(?: points)?|"
    r"plus|good to have|tercih sebebi|tercihen|arti|avantaj(?:li)?)\s*:\s*\S")
_INLINE_REQ_LEAD = re.compile(
    r"^\W*(requirements|required|must have|must-have|gereksinimler|aranan nitelikler)\s*:\s*\S")


def section_lines(text: str) -> list[tuple[int, int, str]]:
    """Her satır için (başlangıç, bitiş, "required" | "preferred" | "header").
    Başlık satırlarına göre bölüm değişir; tercih bölümünden sonra yeni bir ana
    başlık gelirse zorunluya döner. Satır içinde "... is a plus" geçen satırlar
    da tercih sayılır."""
    out = []
    mode = "required"
    pos = 0
    for line in (text or "").splitlines(keepends=True):
        start, pos = pos, pos + len(line)
        folded = fold(line).strip()
        if _INLINE_PREF_LEAD.search(folded):
            out.append((start, pos, "preferred"))
            continue
        if _INLINE_REQ_LEAD.search(folded):
            mode = "required"
            out.append((start, pos, "required"))
            continue
        is_header = len(folded) < 60 and (folded.endswith(":") or len(folded.split()) <= 6)
        if is_header and _PREFERRED_HEADERS.search(folded):
            mode = "preferred"
            out.append((start, pos, "header"))
            continue
        if is_header and _REQUIRED_HEADERS.search(folded):
            mode = "required"
            out.append((start, pos, "header"))
            continue
        kind = "preferred" if mode == "preferred" or _INLINE_PREF.search(folded) else "required"
        out.append((start, pos, kind))
    return out


def split_sections(text: str) -> tuple[str, str]:
    """(zorunlu/genel metin, tercih sebebi metni)."""
    required, preferred = [], []
    for start, end, kind in section_lines(text):
        if kind != "header":
            (preferred if kind == "preferred" else required).append(text[start:end])
    return "".join(required), "".join(preferred)


# --- Bilgi sinyalleri (eleme yok) ---------------------------------------------------

_YEARS_PATTERNS = [
    # "3+ years of experience", "at least 2 years experience", "2-4 years of professional"
    re.compile(r"(\d{1,2})\s*(?:\+|plus)?\s*(?:-|to|–)?\s*(?:\d{1,2})?\s*\+?\s*(?:years?|yrs?)"
               r"\b[^.\n]{0,60}?(?:experience|exp\b|professional|commercial|hands-on|working)"),
    re.compile(r"(?:experience|deneyim|tecrube)[^.\n]{0,40}?(\d{1,2})\s*\+?\s*(?:years?|yil)"),
    # "en az 3 yıl deneyimli", "3+ yıl iş tecrübesi"
    re.compile(r"(\d{1,2})\s*\+?\s*(?:-\s*\d{1,2}\s*)?yil(?:lik)?\b[^.\n]{0,50}?"
               r"(?:deneyim|tecrube|calismis)"),
]

_SENIOR_TITLE = re.compile(r"\b(senior|sr\.?|lead|principal|staff|architect|head of|manager|"
                           r"kidemli|takim lideri|mudur|yonetici)\b")
_JUNIOR_TITLE = re.compile(r"\b(junior|jr\.?|intern|internship|stajyer|staj|graduate|new grad|"
                           r"entry[ -]level|trainee|yeni mezun|associate|ime)\b")
_OTHER_LANGUAGES = re.compile(
    r"\b(?:fluent|native|business[- ]level|proficient|excellent)\s+(?:in\s+)?"
    r"(german|french|dutch|polish|spanish|italian|portuguese|swedish|danish|norwegian|"
    r"finnish|czech|japanese|korean|chinese|mandarin|hebrew|arabic|russian)\b|"
    r"\b(german|french|dutch|polish|spanish|italian|portuguese|swedish|japanese|korean)\s+"
    r"(?:is\s+)?(?:required|mandatory|is a must|speaker)\b|"
    r"\b(almanca|fransizca|ispanyolca|italyanca|rusca|arapca|japonca)\b")
_RESIDENCY = re.compile(
    r"\b(us|u\.s\.|usa|united states|uk|canada|eu|europe|latam|north america|australia)"
    r"[- ](?:only|based only|residents? only|citizens? only)\b|"
    r"\bmust (?:be|reside|live) (?:located |based )?in (?:the )?"
    r"(us|u\.s\.|usa|united states|uk|canada|europe|the eu|germany|poland|india|brazil)\b|"
    r"\b(?:security clearance|green card|us citizen(?:ship)?|work authorization in the us)\b")
_ISTANBUL = re.compile(r"\bistanbul\b")
_REMOTE = re.compile(r"\b(remote|uzaktan|fully remote|work from home|evden)\b")
_ANYWHERE = re.compile(r"\b(worldwide|anywhere|global|turkey|turkiye|izmir|isparta|ankara|"
                       r"antalya|kocaeli|bursa|emea)\b")
_REGION_ONLY = re.compile(r"^\W*(?:remote[\s,\-–]*)?(us|usa|u\.s\.|united states|canada|uk|"
                          r"united kingdom|north america|latam|latin america|australia|india|"
                          r"brazil|mexico|germany|poland|philippines|oceania|asia|apac|africa|"
                          r"new zealand|singapore|japan|spain|portugal|france|netherlands)\b|"
                          r"\bonly\b")
_EUROPE = re.compile(r"\b(europe|eu|cet|european)\b")


@dataclass
class AtsResult:
    score: int
    skill_score: int | None
    language: str
    job_skills_required: list[str]
    job_skills_preferred: list[str]
    matched: list[str]
    missing_in_cv_but_in_inventory: list[str]
    missing_entirely: list[str]
    required_years: int | None
    signals: list[str] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)
    low_confidence: bool = False

    def to_dict(self) -> dict:
        d = asdict(self)
        labels = {k: s.label for k, s in load_skills().items()}
        for key in ("job_skills_required", "job_skills_preferred", "matched",
                    "missing_in_cv_but_in_inventory", "missing_entirely"):
            d[key + "_labels"] = [labels.get(k, k) for k in d[key]]
        return d


def detect_language(text: str) -> str:
    folded = f" {fold(text)} "
    tr = sum(folded.count(w) for w in (" ve ", " ile ", " icin ", " bir ", " olarak ",
                                         " deneyim", " sahip ", " olan "))
    tr += len(re.findall(r"[çğışöüÇĞİŞÖÜ]", text or "")) // 3
    en = sum(folded.count(w) for w in (" the ", " and ", " with ", " for ", " you ",
                                         " experience ", " our ", " will "))
    return "tr" if tr > en else "en"


def required_years(text: str) -> int | None:
    folded = fold(text)
    years = []
    for pattern in _YEARS_PATTERNS:
        for m in pattern.finditer(folded):
            value = int(m.group(1))
            if 0 < value <= 15:
                years.append(value)
    return max(years) if years else None


def score_job(
    job_text: str,
    cv_text: str,
    inventory_skills: set[str] | None = None,
    title: str = "",
    location: str = "",
) -> AtsResult:
    """İlanı CV metnine göre puanlar.

    `cv_text`: ATS'ye gidecek CV'nin düz metni (ilana özel ya da temel CV).
    `inventory_skills`: adayın envanterindeki tüm beceriler (CV'ye eklenebilecek
    olanları ayırmak için). Verilmezse CV metninden çıkarılır.
    """
    skills = load_skills()
    lines = section_lines(job_text)
    req_text = "".join(job_text[a:b] for a, b, kind in lines if kind == "required")
    pref_ranges = [(a, b) for a, b, kind in lines if kind == "preferred"]
    job_spans = analyze(job_text)
    req_direct, pref_direct = set(), set()
    for key, spans in job_spans.items():
        if any(not any(a <= s < b for a, b in pref_ranges) for s, _ in spans):
            req_direct.add(key)
        else:
            pref_direct.add(key)
    req = expand_implied(req_direct) | extract_skills(title)
    pref = expand_implied(pref_direct) - req
    cv_skills = extract_skills(cv_text)
    inv = expand_implied(inventory_skills) if inventory_skills is not None else cv_skills

    # "spring" gibi kapsayan becerileri, daha özeli (spring_boot) ilanda zaten
    # varsa ayrıca saymayalım; aksi halde aynı şey iki kez ağırlık alır.
    implied_by_req = set()
    for k in req:
        implied_by_req |= set(skills[k].implies)
    req_scored = {k for k in req if k not in implied_by_req or k in {"java", "python", "csharp", "go"}}
    pref_scored = {k for k in pref if k not in implied_by_req}

    folded_job = fold(job_text)

    def weight(key: str, preferred: bool) -> float:
        w = skills[key].weight * (0.5 if preferred else 1.0)
        mentions = len(job_spans.get(key, ()))
        return w * (1.25 if mentions >= 2 and not preferred else 1.0)

    total = sum(weight(k, False) for k in req_scored) + sum(weight(k, True) for k in pref_scored)
    got = sum(weight(k, False) for k in req_scored if k in cv_skills) + \
        sum(weight(k, True) for k in pref_scored if k in cv_skills)
    skill_score = round(100 * got / total) if total else None

    job_all = req_scored | pref_scored
    matched = sorted(job_all & cv_skills)
    addable = sorted((job_all - cv_skills) & inv)
    missing = sorted(job_all - cv_skills - inv)

    # Sinyaller yalnızca bilgi amaçlıdır: puanı değiştirmez, ilanı elemez.
    # Kişiye özel karar (konum, kıdem, şirket tercihleri) Arama Profilinden
    # yapay zeka değerlendirmesinde verilir.
    signals: list[str] = []
    flags: list[str] = []

    years = required_years(req_text) or required_years(job_text)
    if years is not None and years >= 2:
        signals.append(f"{years}+ yıl deneyim isteniyor")

    folded_title = fold(title)
    if _SENIOR_TITLE.search(folded_title) and not _JUNIOR_TITLE.search(folded_title):
        signals.append("Kıdemli unvan")
    elif _JUNIOR_TITLE.search(folded_title):
        signals.append("Junior / staj unvanı")

    lang = _OTHER_LANGUAGES.search(folded_job)
    if lang:
        signals.append(f"Başka dil şartı: {next(g for g in lang.groups() if g)}")
    res = _RESIDENCY.search(folded_job)
    if res:
        signals.append(f"İkamet/çalışma izni şartı: {res.group(0).strip()}")

    loc = fold(location)
    if _ISTANBUL.search(loc) and not _REMOTE.search(loc):
        signals.append("Konum: İstanbul (uzaktan belirtilmemiş)")
    elif not loc and _ISTANBUL.search(folded_job) and not _REMOTE.search(folded_job):
        signals.append("İlan metninde İstanbul geçiyor; konum belirsiz")
    if loc and not _ANYWHERE.search(loc):
        if _REGION_ONLY.search(loc) and not res:
            signals.append(f"Sadece belirli bölgeden: {location}")
        elif _EUROPE.search(loc):
            signals.append(f"Bölge: {location}; Türkiye dahil mi belirsiz")

    base = skill_score if skill_score is not None else 40
    # Az sayıda beceri tespit edilen ilanlarda %100 kapsama yanıltıcı: puanı
    # bilinmeyen uyuma (40) doğru çek. 5+ beceride tam güven.
    confidence = min(1.0, len(job_all) / 5)
    base = round(confidence * base + (1 - confidence) * 40)
    score = max(0, min(100, base))
    low_conf = len(job_all) < 3
    if low_conf:
        flags.append("İlanda çok az teknik beceri tespit edildi; puan güvenilir değil")

    return AtsResult(
        score=score,
        skill_score=skill_score,
        language=detect_language(job_text),
        job_skills_required=sorted(req_scored),
        job_skills_preferred=sorted(pref_scored),
        matched=matched,
        missing_in_cv_but_in_inventory=addable,
        missing_entirely=missing,
        required_years=years,
        signals=signals,
        flags=flags,
        low_confidence=low_conf,
    )
