"""Paket içeriği üretimi: ilana özel CV (yapılandırılmış), cover letter, form cevapları.

Her serbest metin `finalize_text` doğrulayıcısından geçer; desteklenmeyen
cümleler çıkarılır ve `removed` listesine yazılır. Kısa olgular (başlıklar,
kurumlar, beceriler, eğitim) deterministik olarak Hayat Belgesinde aranır.
Tercih cevapları (maaş, başlangıç, çalışma izni...) Arama Profilinden gelir ve
Hayat Belgesi doğrulamasına girmez (kaynak: profil).
"""

from __future__ import annotations

import asyncio
import logging
import re

from app.ai import grounding, signature
from app.ai.router import run_task
from app.ats.engine import fold

log = logging.getLogger(__name__)

TR_WORDS = {"ve", "bir", "için", "ile", "olarak", "bu", "da", "de", "olan", "deneyim", "aranan",
            "nitelikler", "iş", "tanımı", "çalışma", "yazılım", "geliştirme", "en", "az", "mezun",
            "tercihen", "sahip", "konusunda", "bilgi", "ekibimize", "arıyoruz", "olmak"}
EN_WORDS = {"the", "and", "with", "for", "you", "we", "our", "of", "to", "in", "experience",
            "requirements", "responsibilities", "team", "skills", "will", "are", "is", "work",
            "looking", "about", "years", "strong", "knowledge"}


def detect_lang(text: str) -> str:
    """İlan metninin dili: 'tr' | 'en' (basit kelime/harf sayımı)."""
    words = re.findall(r"[a-zA-ZçğıöşüÇĞİÖŞÜ]+", (text or "").lower())
    tr = sum(w in TR_WORDS for w in words) + 2 * len(re.findall(r"[çğışöüİ]", text or ""))
    en = sum(w in EN_WORDS for w in words) * 2
    return "tr" if tr > en else "en"


CV_SCHEMA = {
    "type": "object",
    "required": ["lang", "headline", "summary", "experience", "projects", "skills", "education"],
    "properties": {
        "lang": {"type": "string", "enum": ["tr", "en"]},
        "headline": {"type": "string"},
        "summary": {"type": "string"},
        "experience": {"type": "array", "items": {"type": "object", "required": ["title", "org", "bullets"],
                       "properties": {"title": {"type": "string"}, "org": {"type": "string"},
                                      "dates": {"type": "string"}, "location": {"type": "string"},
                                      "bullets": {"type": "array", "items": {"type": "string"}}}}},
        "projects": {"type": "array", "items": {"type": "object", "required": ["name", "bullets"],
                     "properties": {"name": {"type": "string"}, "link": {"type": "string"},
                                    "dates": {"type": "string"}, "tech": {"type": "string"},
                                    "bullets": {"type": "array", "items": {"type": "string"}}}}},
        "skills": {"type": "array", "items": {"type": "object", "required": ["group", "items"],
                   "properties": {"group": {"type": "string"},
                                  "items": {"type": "array", "items": {"type": "string"}}}}},
        "education": {"type": "array", "items": {"type": "object", "required": ["school"],
                      "properties": {"school": {"type": "string"}, "degree": {"type": "string"},
                                     "dates": {"type": "string"}, "note": {"type": "string"}}}},
        "extras": {"type": "array", "items": {"type": "object", "required": ["label", "text"],
                   "properties": {"label": {"type": "string"}, "text": {"type": "string"}}}},
    },
}

CV_SYSTEM = (
    "İlana özel, tek sayfalık, ATS dostu bir CV içeriği yaz. Yalnızca Hayat Belgesindeki olguları "
    "kullan; ilana göre seç, sırala ve yeniden ifade et. Belgede olmayan teknoloji, sayı, tarih, "
    "kurum, unvan ekleme. Kısa, somut maddeler (deneyim başına en fazla 4, proje başına en fazla 3). "
    "Dil: Arama Profilindeki dil kuralını uygula; kural yoksa ilan dilini kullan ve `lang` alanına yaz."
)

COVER_SYSTEM = (
    "Bu ilan için kısa (180-250 kelime) bir cover letter yaz. Hitapla başlayan düz metin. "
    "İlk cümlede kim olduğunu ve hangi role başvurduğunu söyle. İlandaki 1-2 gereksinimi Hayat "
    "Belgesindeki somut olgularla eşleştir; aynı olguyu iki kez söyleme. Yalnızca Hayat Belgesindeki "
    "olgular; şirket ve ilan hakkında yalnız ilan metninde yazanlar. Şirketle bağ kuran cümleyi yalnız "
    "ilanda somut bir dayanak varsa yaz, yoksa hiç yazma. Eksik yönden söz edeceksen somut adını ver, "
    "yoksa hiç yazma. Arama Profilindeki yazım tarzına ve notlara uy. Kapanış, imza, ad, e-posta ya da "
    "telefon satırı YAZMA; imzayı sistem ekler."
)

ANSWER_KEYS = {
    "why_company": "free", "about": "free", "salary": "pref", "start_date": "pref",
    "notice_period": "pref", "work_authorization": "pref", "remote": "pref", "relocation": "pref",
    "years_experience": "free", "how_heard": "pref",
}
ANSWERS_SCHEMA = {
    "type": "object", "required": ["answers"],
    "properties": {"answers": {"type": "array", "items": {
        "type": "object", "required": ["key", "question", "answer"],
        "properties": {"key": {"type": "string", "enum": list(ANSWER_KEYS)},
                       "question": {"type": "string"}, "answer": {"type": "string"}}}}},
}
ANSWERS_SYSTEM = (
    "Başvuru formlarındaki yaygın sorulara bu ilan için kısa cevaplar yaz. Anahtarlar: "
    "why_company (neden bu şirket, 2-3 cümle), about (kendini tanıt, 2-3 cümle), salary (maaş "
    "beklentisi), start_date (başlangıç), notice_period, work_authorization (çalışma izni), "
    "remote (uzaktan/şehir tercihi), relocation, years_experience, how_heard. Tercih cevaplarını "
    "(maaş, başlangıç, izin, konum, taşınma) yalnızca Arama Profilinden al; profilde yoksa cevabı "
    "boş bırak. Kişi hakkındaki olgular yalnızca Hayat Belgesinden. Her cevabın ilk cümlesi soruyu "
    "doğrudan yanıtlasın. why_company'de şirketle bağı yalnız ilan metninde somut bir dayanak varsa kur, "
    "yoksa o cümleyi yazma. Eksik yönden söz edeceksen somut adını ver, yoksa hiç yazma. Aynı olguyu "
    "iki kez söyleme."
)


def _job_context(job) -> str:
    return (f"İLAN\nBaşlık: {job.title}\nŞirket: {job.company}\nKonum: {job.location}\n"
            f"Uzaktan: {job.remote}\nMaaş: {job.salary}\n\n{(job.description or '')[:8000]}")


def _corpus() -> str:
    from app.knowledge.store import corpus

    return corpus()


def _fact_ok(text: str, corpus: grounding.Corpus, context: str) -> tuple[bool, list[str]]:
    """Kısa olgu (kurum, unvan, beceri) deterministik olarak desteklenir mi?"""
    if not (text or "").strip():
        return True, []
    hard, _soft, _terms = grounding.deterministic_check(text, corpus, context)
    return (not hard), hard


async def _final(text: str, kind: str, lang: str, context: str, corpus_text: str,
                 section: str, removed: list) -> str:
    if not (text or "").strip():
        return ""
    res = await grounding.finalize_text(text, kind, lang, context, corpus_text=corpus_text)
    for r in res["grounding"].get("removed", []):
        removed.append({"section": section, "text": r.get("text", ""),
                        "reasons": r.get("reasons") or [r.get("verdict", "")]})
    for r in res["grounding"].get("rewrites", []):
        removed.append({"kind": "rewrite", "section": section, "from": r.get("from", ""),
                        "to": r.get("to", ""), "reasons": r.get("reasons") or []})
    for s in res["style"].get("dropped", []):
        removed.append({"section": section, "text": s, "reasons": ["üslup"]})
    return res["text"].strip()


def _entity_ok(name: str, corpus: grounding.Corpus) -> bool:
    """Kurum/okul/proje adı Hayat Belgesinde birebir geçmeli (ek varsa kök: "X'da" -> X)."""
    n = (name or "").strip()
    if not n:
        return False
    if corpus.has_phrase(n):
        return True
    stem = re.split(r"['’]", n)[0].strip()
    return bool(stem) and stem != n and corpus.has_phrase(stem)


def _bullets_from(text: str) -> list[str]:
    out = []
    for line in (text or "").splitlines():
        line = re.sub(r"^\s*(?:[-•*▪●]|\d+[.)])\s+", "", line).strip()
        if line:
            out.append(line)
    return out


def _addable_note(labels: list[str]) -> str:
    if not labels:
        return ""
    return ("\n\nATS: İlanın istediği ve Hayat Belgesinde olan şu becerileri CV'ye MUTLAKA koy "
            "(beceriler bölümüne, Hayat Belgesinde dayanağı varsa ilgili maddeye de), ilandaki "
            "yazımı kullan: " + ", ".join(labels))


async def generate_cv(job, lang_hint: str, addable: list[str] | None = None
                      ) -> tuple[dict, str, list, int]:
    """(cv_json, lang, removed, ai_calls). cv_json yalnızca doğrulanmış içerik taşır.

    `addable`: ilanın istediği, kişide olan ama temel CV'de olmayan beceri anahtarları
    (ats.potential.addable). Yazıma zorunlu girdi olarak verilir; çıktıda yoksa kod, Hayat
    Belgesinde geçiyorsa beceriler bölümüne ekler. Doğrulama ve üslup kodla yapılır: tek çağrı."""
    from app.ats.engine import load_skills

    context = _job_context(job)
    corpus_text = _corpus()
    corpus = grounding.Corpus(corpus_text)
    known = load_skills()
    addable = [k for k in (addable or []) if k in known]
    job_text = f"{job.title}\n{job.description or ''}"
    labels = [mirror_label(k, job_text) for k in addable]
    raw = await run_task("cv", CV_SYSTEM, f"{context}\n\nİlan dili (otomatik tespit): {lang_hint}"
                         + _addable_note(labels),
                         CV_SCHEMA, lang=lang_hint, knowledge_query=f"{job.title} {job.description[:1500]}",
                         max_tokens=4096)
    ai_calls = 1
    lang = raw.get("lang") if raw.get("lang") in ("tr", "en") else lang_hint
    removed: list = []

    def entity(text: str, section: str) -> str:
        if not _entity_ok(text, corpus):
            removed.append({"section": section, "text": text, "reasons": ["Ad Hayat Belgesinde birebir geçmiyor"]})
            return ""
        return text.strip()

    def fact(text: str, section: str) -> str:
        ok, why = _fact_ok(text, corpus, context)
        if not ok:
            removed.append({"section": section, "text": text, "reasons": why})
            return ""
        return text.strip()

    async def entry(e: dict, kind: str) -> dict | None:
        head = e.get("org") if kind == "experience" else e.get("name")
        if not entity(head or "", kind):
            removed.extend({"section": kind, "text": b, "reasons": [f"Girdi düştü: {head}"]}
                           for b in e.get("bullets") or [] if b.strip())
            return None
        title = fact(e.get("title", ""), kind) if kind == "experience" else ""
        dates = fact(e.get("dates", ""), kind)
        bullets = [b for b in e.get("bullets") or [] if b.strip()]
        text = "\n".join(f"- {b.strip()}" for b in bullets)
        final = _final_code(text, lang, context, corpus_text, kind, removed) if text else ""
        out = dict(e)
        out.update({"title": title, "dates": dates, "bullets": _bullets_from(final)})
        if kind == "projects":
            out["tech"] = ", ".join(t for t in (x.strip() for x in (e.get("tech") or "").split(","))
                                    if t and fact(t, "projects"))
            out["link"] = e.get("link", "") if corpus.has_phrase(e.get("link", "") or "§") else ""
        return out

    summary = _final_code(raw.get("summary", ""), lang, context, corpus_text, "summary", removed)
    exp = await asyncio.gather(*(entry(e, "experience") for e in raw.get("experience") or []))
    proj = await asyncio.gather(*(entry(e, "projects") for e in raw.get("projects") or []))
    skills = []
    for g in raw.get("skills") or []:
        items = [i for i in (x.strip() for x in g.get("items") or []) if i and fact(i, "skills")]
        if items:
            skills.append({"group": g.get("group", ""), "items": items})
    education = []
    for ed in raw.get("education") or []:
        if not entity(ed.get("school", ""), "education"):
            continue
        education.append({"school": ed["school"], "degree": fact(ed.get("degree", ""), "education"),
                          "dates": fact(ed.get("dates", ""), "education"),
                          "note": fact(ed.get("note", ""), "education")})
    def extra_ok(x: dict) -> bool:
        # Ek bilgi (dil, sertifika): metin birebir ya da tüm kelimeleri belgede geçmeli.
        t = x.get("text", "")
        words = re.findall(r"[\wçğıöşüÇĞİÖŞÜ+#]+", t)
        if _entity_ok(t, corpus) or (words and all(corpus.has_phrase(w) for w in words)
                                      and _fact_ok(t, corpus, context)[0]):
            return True
        removed.append({"section": "extras", "text": t, "reasons": ["Hayat Belgesinde birebir geçmiyor"]})
        return False

    extras = [x for x in raw.get("extras") or [] if extra_ok(x)]
    cv = {"headline": fact(raw.get("headline", ""), "headline"), "summary": summary,
          "experience": [e for e in exp if e], "projects": [p for p in proj if p],
          "skills": skills, "education": education, "extras": extras}
    cv["skills"] = ensure_skills(cv["skills"], addable, job_text, corpus_text, lang)
    return cv, lang, removed, ai_calls


def _final_code(text: str, lang: str, context: str, corpus_text: str, section: str,
                removed: list) -> str:
    """Paket CV yolu: doğrulama ve üslup yalnız kodla (0 çağrı)."""
    if not (text or "").strip():
        return ""
    res = grounding.finalize_text_code(text, lang, context, corpus_text=corpus_text)
    for r in res["grounding"]["removed"]:
        removed.append({"section": section, "text": r["text"], "reasons": r["reasons"]})
    for t in res["style"]["dropped"]:
        removed.append({"section": section, "text": t, "reasons": ["üslup"]})
    return res["text"]


def mirror_label(key: str, job_text: str) -> str:
    """Becerinin CV'de yazılacak adı; ilan farklı bir yazım kullanıyorsa onu da parantezle
    ekler ("Go (Golang)"), gerçek ATS'ler kelime arar."""
    from app.ats.engine import fold, load_skills, surface_forms

    label = load_skills()[key].label if key in load_skills() else key
    form = (surface_forms(job_text).get(key) or "").strip()
    if form and len(form) <= 20 and fold(form) != fold(label) and fold(form) not in fold(label):
        return f"{label} ({form})"
    return label


def ensure_skills(groups: list[dict], addable: list[str], job_text: str, corpus_text: str,
                  lang: str) -> list[dict]:
    """Yazımın atladığı `addable` becerileri beceriler bölümüne ekler (yalnız Hayat Belgesinde
    geçenler; uydurma yok) ve ilanın yazımını aynalar. Grup listesinin kopyasını döner."""
    from app.ats.engine import extract_skills, specific_skills, surface_forms

    groups = [{"group": g.get("group", ""), "items": list(g.get("items") or [])} for g in groups or []]
    life = extract_skills(corpus_text or "", implied=False)  # yalnız belgede adı geçenler
    forms = surface_forms(job_text)

    def cv_skill_keys() -> set[str]:
        return extract_skills("\n".join(", ".join(g["items"]) for g in groups))

    # Yazım aynalama: CV'deki beceri adı ilanın yazımını içermiyorsa parantezle ekle.
    for g in groups:
        for i, item in enumerate(g["items"]):
            for key in sorted(specific_skills(item)):
                form = (forms.get(key) or "").strip()
                if form and len(form) <= 20 and fold(form) not in fold(item):
                    g["items"][i] = f"{item} ({form})"
                    break
    have = cv_skill_keys()
    extra = [mirror_label(k, job_text) for k in addable if k not in have and k in life]
    if extra:
        name = "Ek" if lang == "tr" else "Additional"
        if groups:
            groups[0]["items"] += extra
        else:
            groups.append({"group": name, "items": extra})
    return groups


def cv_text(cv: dict, applicant: dict | None = None) -> str:
    """Paket CV'sinin ATS'nin göreceği düz metni (PDF ile aynı içerik)."""
    applicant = applicant or {}
    lines = [applicant.get("name", ""), cv.get("headline", ""), cv.get("summary", "")]
    for e in cv.get("experience") or []:
        lines += [" ".join(x for x in (e.get("title", ""), e.get("org", ""), e.get("dates", "")) if x)]
        lines += e.get("bullets") or []
    for p in cv.get("projects") or []:
        lines += [" ".join(x for x in (p.get("name", ""), p.get("dates", "")) if x), p.get("tech", "")]
        lines += p.get("bullets") or []
    for g in cv.get("skills") or []:
        lines.append(f"{g.get('group', '')}: " + ", ".join(g.get("items") or []))
    for ed in cv.get("education") or []:
        lines.append(" ".join(x for x in (ed.get("school", ""), ed.get("degree", ""),
                                          ed.get("note", "")) if x))
    for x in cv.get("extras") or []:
        lines.append(f"{x.get('label', '')}: {x.get('text', '')}")
    return "\n".join(line for line in lines if line)


CLOSINGS = signature.CLOSINGS
_CLOSING_RX = signature.CLOSING_RX


def split_signature(text: str, name: str = "") -> tuple[str, str]:
    """Metnin sonundaki kapanış, ad ve iletişim satırlarını ayırır: (gövde, kapanış kalıbı)."""
    return signature.strip_signature(text, name)


def attach_signature(body: str, closing: str, name: str, lang: str, email: str = "",
                     phone: str = "") -> str:
    return signature.sign(body, name=name, email=email, phone=phone, lang=lang, closing=closing or "")


async def generate_cover_letter(job, lang: str, applicant_name: str) -> tuple[str, list]:
    """Yaz -> finalize (kod denetimleri, koşullu tek yeniden yazım) -> tek imza.
    Bağımsız inceleme çağrısı YOK (yalnız kampanya e-postalarında)."""
    context = _job_context(job)
    raw = await run_task("cover_letter", COVER_SYSTEM,
                         f"{context}\n\nDil: {lang}",
                         None, lang=lang, knowledge_query=f"{job.title} {job.description[:1500]}")
    text = raw if isinstance(raw, str) else str(raw.get("text", "")) if isinstance(raw, dict) else ""
    contact = signature.applicant_contact(applicant_name)
    name = applicant_name or contact["name"]
    removed: list = []
    body, closing = split_signature(text, name)  # imza doğrulayıcıya girmez
    corpus_text = _corpus()
    out = await _final(body, "cover_letter", lang, context, corpus_text, "cover_letter", removed)
    return attach_signature(out, closing, name, lang, contact["email"], contact["phone"]), removed


async def generate_answers(job, lang: str) -> tuple[list[dict], list]:
    context = _job_context(job)
    raw = await run_task("answers", ANSWERS_SYSTEM, f"{context}\n\nDil: {lang}", ANSWERS_SCHEMA,
                         lang=lang, knowledge_query=job.title)
    corpus_text = _corpus()
    removed: list = []
    out = []
    for a in raw.get("answers") or []:
        key = a.get("key")
        if key not in ANSWER_KEYS:
            continue
        ans = (a.get("answer") or "").strip()
        source = "profile"
        if ANSWER_KEYS[key] == "free" and ans:
            ans = await _final(ans, "answers", lang, context, corpus_text, f"answers.{key}", removed)
            source = "life_doc"
        out.append({"key": key, "question": a.get("question", ""), "answer": ans, "source": source})
    return out, removed


def edit_warnings(text: str, context: str = "") -> list[str]:
    """Kullanıcı düzenlemesi doğrulayıcıdan geçmez; yalnızca uyarı üretir (yapay zekasız)."""
    corpus = grounding.Corpus(_corpus())
    warns = []
    for s in grounding.split_sentences(text or ""):
        hard, _soft, _ = grounding.deterministic_check(s.text, corpus, context)
        if hard:
            warns.append(f"“{s.text[:80]}”: {'; '.join(hard)}")
    return warns
