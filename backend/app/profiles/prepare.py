"""Site profil paketi üretimi: tek `cv` çağrısı + kod içi doğrulama ve sınır kesme.

Doğrulama tamamen kod içidir (ek sağlayıcı çağrısı YOK, site başına tek çağrı kuralı):
- serbest metinler cümle cümle `grounding.deterministic_check` ile denetlenir; Hayat Belgesinde
  olmayan teknoloji, sayı, ad ya da tarih içeren cümle düşer; üslup denetiminden kalan cümle
  düşer; yakın-yinelenen cümle ayıklanır (`grounding.dedupe_sentences`);
- kurum/okul adları Hayat Belgesinde birebir geçmeli, beceriler ve tarihler belgede olmalı;
- her alanın uzunluk ve adet sınırı kodda uygulanır (sözcük sınırında kesilir).
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path

from app.ai import grounding
from app.ai.router import run_task
from app.apply.generate import _entity_ok, _fact_ok

SITES = ("linkedin", "indeed", "kariyernet")
SITE_LABELS = {"linkedin": "LinkedIn", "indeed": "Indeed", "kariyernet": "Kariyer.net"}
MAX_TOKENS = 4096

# Sınırlar (karakter / adet). LinkedIn değerleri sitenin kendi sınırları.
LIMITS = {
    "linkedin": {"headline": 220, "about": 2600, "description": 2000, "skills": 50,
                 "experiences": 15, "education": 10, "short": 100},
    "indeed": {"headline": 150, "summary": 2000, "description": 2000, "skills": 50,
               "experiences": 15, "education": 10, "short": 100},
    "kariyernet": {"ozet": 2000, "aciklama": 2000, "yetenekler": 50, "deneyimler": 15,
                   "egitim": 10, "yabanci_diller": 10, "short": 100},
}

_S = {"type": "string"}
_EXP = {"type": "object", "required": ["title", "company"],
        "properties": {"title": _S, "company": _S, "start": _S, "end": _S, "description": _S}}
_EDU = {"type": "object", "required": ["school"],
        "properties": {"school": _S, "degree": _S, "field": _S, "start": _S, "end": _S}}
_SKILLS = {"type": "array", "items": _S}

SCHEMAS = {
    "linkedin": {"type": "object", "required": ["headline", "about", "experiences", "education", "skills"],
                 "properties": {"headline": _S, "about": _S, "experiences": {"type": "array", "items": _EXP},
                                "education": {"type": "array", "items": _EDU}, "skills": _SKILLS}},
    "indeed": {"type": "object", "required": ["headline", "summary", "experiences", "education", "skills"],
               "properties": {"headline": _S, "summary": _S, "experiences": {"type": "array", "items": _EXP},
                              "education": {"type": "array", "items": _EDU}, "skills": _SKILLS}},
    "kariyernet": {"type": "object", "required": ["ozet", "deneyimler", "egitim", "yetenekler", "yabanci_diller"],
                   "properties": {
                       "ozet": _S,
                       "deneyimler": {"type": "array", "items": {
                           "type": "object", "required": ["pozisyon", "firma"],
                           "properties": {"pozisyon": _S, "firma": _S, "baslangic": _S, "bitis": _S,
                                          "aciklama": _S}}},
                       "egitim": {"type": "array", "items": {
                           "type": "object", "required": ["okul"],
                           "properties": {"okul": _S, "derece": _S, "bolum": _S, "baslangic": _S,
                                          "bitis": _S}}},
                       "yetenekler": _SKILLS,
                       "yabanci_diller": {"type": "array", "items": {
                           "type": "object", "required": ["dil"], "properties": {"dil": _S, "seviye": _S}}}}},
}

_FIELD_NOTES = {
    "linkedin": "headline en fazla 220 karakter (rol + 2-3 somut teknoloji ya da alan), about en fazla "
                "2600 karakter (birinci tekil şahıs, 2-4 kısa paragraf), her deneyimin description'ı en fazla "
                "2000 karakter, skills en fazla 50 kısa beceri adı.",
    "indeed": "headline en fazla 150 karakter, summary en fazla 2000 karakter (birinci tekil şahıs), "
              "her deneyimin description'ı en fazla 2000 karakter, skills en fazla 50 kısa beceri adı.",
    "kariyernet": "Türkçe yaz. ozet en fazla 2000 karakter (birinci tekil şahıs, 'hakkımda' alanı), her "
                  "deneyimin aciklama'sı en fazla 2000 karakter, yetenekler en fazla 50 kısa beceri adı, "
                  "yabanci_diller yalnız Hayat Belgesinde yazan diller ve seviyeleri.",
}

SYSTEM = (
    "Kullanıcının {label} profilini doldurması için alan alan metin hazırla. Yalnızca Hayat Belgesindeki "
    "olguları kullan; belgede olmayan deneyim, teknoloji, sayı, tarih, kurum, unvan, dil ekleme ve "
    "abartma. Firma ve okul adlarını belgede yazdığı gibi yaz. Tarihleri belgede yazdığı gibi ver "
    "(ör. 2024-06 ya da Haziran 2024); bitmemişse bitiş boş. Belgede karşılığı olmayan alanı boş bırak "
    "ya da listeyi boş ver. Aynı olguyu iki kez söyleme, iltifat ve klişe yok. İmza, e-posta, telefon, "
    "adres, parola ya da kimlik numarası yazma. Alan kuralları: {notes}"
)


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def clip(text: str, limit: int) -> str:
    """Metni `limit` karaktere sözcük sınırında keser (kodda, modele güvenmeden)."""
    t = (text or "").strip()
    if len(t) <= limit:
        return t
    cut = t[:limit]
    sp = max(cut.rfind(" "), cut.rfind("\n"))
    if sp >= limit * 0.6:
        cut = cut[:sp]
    return cut.rstrip(" ,;:-\n")


def _corpus_text() -> str:
    from app.knowledge.store import corpus

    return corpus()


class _Grounder:
    def __init__(self, corpus_text: str, lang: str):
        self.corpus = grounding.Corpus(corpus_text)
        self.lang = lang
        self.removed: list[dict] = []

    def _drop(self, section: str, text: str, reasons: list[str]) -> None:
        self.removed.append({"section": section, "text": text, "reasons": reasons})

    def text(self, value: str, section: str, limit: int) -> str:
        """Serbest metin: desteksiz ve üslup sorunlu cümleler düşer, yinelenenler ayıklanır, kesilir."""
        from app.ai.style import check

        value = re.sub(r"\s*—\s*", ", ", (value or "").strip())
        if not value:
            return ""
        sentences = grounding.split_sentences(value)
        drop: dict[int, str] = {}
        for i, s in enumerate(sentences):
            hard, _soft, _terms = grounding.deterministic_check(s.text, self.corpus)
            if hard:
                drop[i] = ""
                self._drop(section, s.text, hard)
                continue
            issues = check(s.text, self.lang)
            if issues:
                drop[i] = ""
                self._drop(section, s.text, ["üslup: " + "; ".join(x.message for x in issues)])
        out = grounding._rebuild(value, sentences, drop) if drop else value
        out, dups = grounding.dedupe_sentences(out)
        for d in dups:
            self._drop(section, d, ["yinelenen cümle"])
        return clip(out, limit)

    def entity(self, value: str, section: str, limit: int) -> str:
        v = (value or "").strip()
        if not v:
            return ""
        if not _entity_ok(v, self.corpus):
            self._drop(section, v, ["Ad Hayat Belgesinde birebir geçmiyor"])
            return ""
        return clip(v, limit)

    def fact(self, value: str, section: str, limit: int) -> str:
        v = (value or "").strip()
        if not v:
            return ""
        ok, why = _fact_ok(v, self.corpus, "")
        if not ok:
            self._drop(section, v, why)
            return ""
        return clip(v, limit)

    def word(self, value: str, section: str, limit: int) -> str:
        """Beceri ya da dil adı: tüm sözcükleri belgede geçmeli."""
        v = (value or "").strip()
        if not v:
            return ""
        words = re.findall(r"[\wçğıöşüÇĞİÖŞÜ+#.]+", v)
        if _entity_ok(v, self.corpus) or (words and all(self.corpus.has_phrase(w.strip(".")) for w in words)
                                          and _fact_ok(v, self.corpus, "")[0]):
            return clip(v, limit)
        self._drop(section, v, ["Hayat Belgesinde geçmiyor"])
        return ""


def _skills(g: _Grounder, items, section: str, max_n: int, short: int) -> list[str]:
    out, seen = [], set()
    for s in items or []:
        v = g.word(str(s), section, short)
        if v and v.casefold() not in seen:
            seen.add(v.casefold())
            out.append(v)
    return out[:max_n]


def _ground(site: str, raw: dict, g: _Grounder) -> dict:
    lim = LIMITS[site]
    short = lim["short"]
    if site in ("linkedin", "indeed"):
        exps = []
        for e in (raw.get("experiences") or [])[:lim["experiences"]]:
            company = g.entity(e.get("company", ""), "experiences", short)
            if not company:
                if (e.get("description") or "").strip():
                    g._drop("experiences", e["description"], [f"Girdi düştü: {e.get('company', '')}"])
                continue
            exps.append({"title": g.fact(e.get("title", ""), "experiences", short), "company": company,
                         "start": g.fact(e.get("start", ""), "experiences", 40),
                         "end": g.fact(e.get("end", ""), "experiences", 40),
                         "description": g.text(e.get("description", ""), "experiences", lim["description"])})
        edu = []
        for e in (raw.get("education") or [])[:lim["education"]]:
            school = g.entity(e.get("school", ""), "education", short)
            if not school:
                continue
            edu.append({"school": school, "degree": g.fact(e.get("degree", ""), "education", short),
                        "field": g.fact(e.get("field", ""), "education", short),
                        "start": g.fact(e.get("start", ""), "education", 40),
                        "end": g.fact(e.get("end", ""), "education", 40)})
        summary_key = "about" if site == "linkedin" else "summary"
        return {"headline": g.text(raw.get("headline", ""), "headline", lim["headline"]),
                summary_key: g.text(raw.get(summary_key, ""), summary_key, lim[summary_key]),
                "experiences": exps, "education": edu,
                "skills": _skills(g, raw.get("skills"), "skills", lim["skills"], short)}
    exps = []
    for e in (raw.get("deneyimler") or [])[:lim["deneyimler"]]:
        firma = g.entity(e.get("firma", ""), "deneyimler", short)
        if not firma:
            if (e.get("aciklama") or "").strip():
                g._drop("deneyimler", e["aciklama"], [f"Girdi düştü: {e.get('firma', '')}"])
            continue
        exps.append({"pozisyon": g.fact(e.get("pozisyon", ""), "deneyimler", short), "firma": firma,
                     "baslangic": g.fact(e.get("baslangic", ""), "deneyimler", 40),
                     "bitis": g.fact(e.get("bitis", ""), "deneyimler", 40),
                     "aciklama": g.text(e.get("aciklama", ""), "deneyimler", lim["aciklama"])})
    edu = []
    for e in (raw.get("egitim") or [])[:lim["egitim"]]:
        okul = g.entity(e.get("okul", ""), "egitim", short)
        if not okul:
            continue
        edu.append({"okul": okul, "derece": g.fact(e.get("derece", ""), "egitim", short),
                    "bolum": g.fact(e.get("bolum", ""), "egitim", short),
                    "baslangic": g.fact(e.get("baslangic", ""), "egitim", 40),
                    "bitis": g.fact(e.get("bitis", ""), "egitim", 40)})
    langs = []
    for d in (raw.get("yabanci_diller") or [])[:lim["yabanci_diller"]]:
        dil = g.word(d.get("dil", ""), "yabanci_diller", short)
        if dil:
            seviye = (d.get("seviye") or "").strip()
            langs.append({"dil": dil, "seviye": g.word(seviye, "yabanci_diller", 40) if seviye else ""})
    return {"ozet": g.text(raw.get("ozet", ""), "ozet", lim["ozet"]), "deneyimler": exps, "egitim": edu,
            "yetenekler": _skills(g, raw.get("yetenekler"), "yetenekler", lim["yetenekler"], short),
            "yabanci_diller": langs}


def cv_path() -> Path:
    """Kullanıcının ana CV'si (CV_PATH, kullanıcı başına `profile/cv.pdf`)."""
    from app.config import settings

    return Path(settings.CV_PATH).expanduser()


def cv_info() -> dict:
    path = cv_path()
    if path.is_file():
        return {"available": True, "url": "/api/profiles/cv.pdf", "filename": path.name, "reason": ""}
    return {"available": False, "url": "", "filename": "", "reason": "Önce CV oluştur."}


async def prepare(site: str, lang: str | None = None) -> dict:
    """Tek sağlayıcı çağrısı; sağlayıcı yoksa/sınırdaysa run_task çağrı yapmadan hata atar."""
    if site not in SITES:
        raise KeyError(site)
    lg = "tr" if site == "kariyernet" else (lang if lang in ("tr", "en") else "tr")
    system = SYSTEM.format(label=SITE_LABELS[site], notes=_FIELD_NOTES[site])
    prompt = (f"Site: {SITE_LABELS[site]}\nDil: {lg}\nHayat Belgesindeki tüm deneyim, eğitim, beceri ve "
              "dil bilgisinden bu sitenin profil alanlarını doldur.")
    raw = await run_task("cv", system, prompt, SCHEMAS[site], lang=lg,
                         knowledge_query="deneyim eğitim beceri proje dil özet", max_tokens=MAX_TOKENS,
                         full_knowledge=False)
    if not isinstance(raw, dict):
        raw = {}
    g = _Grounder(_corpus_text(), lg)
    fields = _ground(site, raw, g)
    return {"site": site, "lang": lg, "fields": fields, "removed": g.removed, "created_at": now()}
