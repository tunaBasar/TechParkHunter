"""Claude Desktop için çekirdek akış yardımcıları (ATS, CV girdisi, paket metni, kampanya).

Hepsi KOD: uygulamanın yapay zeka sağlayıcısı burada hiç çağrılmaz. ATS hattı dosyalarına
dokunulmaz, yalnız oradaki yardımcılar içe aktarılır. Paket satırını yazmak için ATS hattında
genel bir fonksiyon olmadığından `insert_ready_packet` ince sarmalayıcıdır.
"""

from __future__ import annotations

import json
import re
import uuid

RULES = [
    "Yalnız Hayat Belgesindeki olgular: kurum, unvan, tarih, sayı, proje uydurma.",
    "Kalıp ifade yok (passionate, team player, dinamik, motivasyonlu vb.); somut iş ve sonuç yaz.",
    "addable becerileri ilanın yazımıyla beceriler bölümüne ve dayanağı olan maddeye koy.",
    "missing beceriler Hayat Belgesinde yok: CV'ye yazma.",
    "Aynı olguyu iki kez söyleme. Tek sayfa.",
]
CV_FORMAT = ("# <başlık satırı>\n<özet paragrafı>\n## Deneyim\n### Unvan | Kurum | Tarih\n- madde\n"
             "## Projeler\n### Ad | Tarih\nTeknoloji: a, b\n- madde\n## Beceriler\n- Grup: a, b\n"
             "## Eğitim\n### Okul | Bölüm | Tarih\nnot")
APPLY_NOTE = ("Başvuru sayfasını aç, formu paketteki CV ve bilgilerle doldur, alanları kontrol et; gönder "
              "düğmesine sen bas. Başvurunu yapınca uygulamada Başvurdum'a bas.")
MAX_REQ = 12
MAX_LIFE = 6


def ats_summary(ats: dict | None, ats_score=None) -> dict:
    """{base{score,source}, potential{score,addable_labels}, missing, packet, score}. Eski biçimde
    (yalnız base/tailored) eksik alanlar mevcut puandan türetilir."""
    ats = ats or {}
    base = {**(ats.get("tailored") or {}), **(ats.get("base") or {})}
    pot = ats.get("potential") or {}
    missing = ats.get("missing") or {}
    packet = ats.get("packet") or None
    out = {
        "base": {"score": base.get("score"), "source": base.get("source") or "inventory"},
        "potential": {"score": pot.get("score", base.get("score")),
                      "addable_labels": pot.get("addable_labels")
                      or base.get("missing_in_cv_but_in_inventory_labels") or []},
        "missing": missing.get("labels") or base.get("missing_entirely_labels") or [],
        "matched": base.get("matched_labels") or [],
        "packet": None if not packet else {
            "score": packet.get("score"), "added_labels": packet.get("added_labels") or [],
            "still_missing": packet.get("still_missing_labels") or packet.get("still_missing") or [],
            "ai_calls": packet.get("ai_calls")},
        "score": ats_score if ats_score is not None else
        (packet or {}).get("score", base.get("score")),
    }
    return out


def requirement_lines(description: str) -> list[str]:
    """İlanın gereksinim cümleleri: beceri ya da yıl geçen zorunlu/tercih satırları (kısa)."""
    from app.ats.engine import fold, section_lines, specific_skills

    text = description or ""
    out: list[str] = []
    for start, end, kind in section_lines(text):
        if kind == "header":
            continue
        line = re.sub(r"^\s*(?:[-•*▪●]|\d+[.)])\s*", "", text[start:end]).strip()
        if not line or len(line) < 4:
            continue
        if specific_skills(line) or re.search(r"\d+\s*\+?\s*(years?|yıl|yil)", fold(line)):
            out.append(("(tercih) " if kind == "preferred" else "") + line[:200])
        if len(out) >= MAX_REQ:
            break
    return out


def addable_spellings(ats: dict, job_text: str) -> list[str]:
    """Eklenecek beceriler, ilanın yazımı aynalanmış hâliyle ("Go (Golang)")."""
    from app.apply.generate import mirror_label

    keys = list((ats.get("potential") or {}).get("addable") or [])
    if not keys:
        return list(ats_summary(ats)["potential"]["addable_labels"])
    return [mirror_label(k, job_text) for k in keys]


def life_snippets(query: str) -> list[dict]:
    from app.knowledge.store import search

    hits = search(query, MAX_LIFE) if query.strip() else []
    return [{"belge": h["filename"], "parca": h["chunk_no"], "metin": h["text"][:600]} for h in hits]


# --- CV markdown -> paket CV sözlüğü ------------------------------------------------------------

_SECTIONS = {
    "experience": ("deneyim", "experience", "is deneyimi", "work experience", "employment"),
    "projects": ("projeler", "projects", "proje"),
    "skills": ("beceriler", "skills", "yetkinlikler", "technical skills", "teknik beceriler"),
    "education": ("egitim", "education"),
}


def _section_of(title: str) -> str:
    from app.ats.engine import fold

    t = fold(title).strip().lower()
    for key, names in _SECTIONS.items():
        if t in names:
            return key
    return "extras"


def parse_cv_markdown(md: str) -> dict:
    cv: dict = {"headline": "", "summary": "", "experience": [], "projects": [], "skills": [],
                "education": [], "extras": []}
    section, entry = "summary", None
    summary: list[str] = []
    extra_title = ""
    for raw in (md or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("### "):
            parts = [p.strip() for p in line[4:].split("|")]
            if section == "experience":
                entry = {"title": parts[0], "org": parts[1] if len(parts) > 1 else "",
                         "dates": parts[2] if len(parts) > 2 else "", "bullets": []}
            elif section == "projects":
                entry = {"name": parts[0], "dates": parts[1] if len(parts) > 1 else "", "tech": "",
                         "bullets": []}
            elif section == "education":
                entry = {"school": parts[0], "degree": parts[1] if len(parts) > 1 else "",
                         "dates": parts[2] if len(parts) > 2 else "", "note": ""}
            else:
                continue
            cv[section].append(entry)
            continue
        if line.startswith("## "):
            section, entry = _section_of(line[3:]), None
            extra_title = line[3:].strip()
            continue
        if line.startswith("# "):
            cv["headline"] = line[2:].strip()
            continue
        bullet = re.match(r"^(?:[-•*▪●]|\d+[.)])\s+(.*)$", line)
        text = bullet.group(1).strip() if bullet else line
        if section == "summary":
            summary.append(text)
        elif section == "skills":
            g, _, items = text.partition(":")
            if not items:
                g, items = "", g
            cv["skills"].append({"group": g.strip(),
                                 "items": [i.strip() for i in items.split(",") if i.strip()]})
        elif section == "extras":
            cv["extras"].append({"label": extra_title, "text": text})
        elif entry is None:
            continue
        elif section == "projects" and re.match(r"^(teknoloji|tech|stack)\s*:", text, re.I):
            entry["tech"] = text.split(":", 1)[1].strip()
        elif section == "education":
            entry["note"] = (entry["note"] + " " + text).strip()
        else:
            entry["bullets"].append(text)
    cv["summary"] = " ".join(summary)
    return cv


def check_cv(cv: dict, *, lang: str, context: str, corpus_text: str) -> tuple[dict, list[dict]]:
    """Kod denetimi (grounding deterministic_check + style.check + dedupe). Desteksiz cümle ve
    Hayat Belgesinde geçmeyen kurum/okul/beceri düşer. (temiz cv, dropped)."""
    from app.ai import grounding
    from app.ats.engine import extract_skills, specific_skills

    corpus = grounding.Corpus(corpus_text)
    dropped: list[dict] = []

    def clean(text: str, where: str) -> str:
        if not (text or "").strip():
            return ""
        res = grounding.finalize_text_code(text, lang, context, corpus_text=corpus_text)
        for r in res["grounding"]["removed"]:
            dropped.append({"bolum": where, "metin": r["text"][:200], "neden": r["reasons"][:3]})
        for t in res["style"]["dropped"]:
            dropped.append({"bolum": where, "metin": t[:200], "neden": ["üslup"]})
        for t in res["style"]["duplicates"]:
            dropped.append({"bolum": where, "metin": t[:200], "neden": ["yineleme"]})
        return res["text"]

    def fact_ok(text: str) -> list[str]:
        if not (text or "").strip():
            return []
        return grounding.deterministic_check(text, corpus, context)[0]

    cv["headline"] = clean(cv.get("headline", ""), "başlık")
    cv["summary"] = clean(cv.get("summary", ""), "özet")
    for sec, head in (("experience", ("title", "org")), ("projects", ("name",)),
                      ("education", ("school", "degree"))):
        kept = []
        for i, e in enumerate(cv.get(sec) or []):
            label = " | ".join(e.get(k, "") for k in head if e.get(k))
            hard = [h for k in head for h in fact_ok(e.get(k, ""))]
            if hard:
                dropped.append({"bolum": sec, "metin": label[:200], "neden": hard[:3]})
                continue
            if "bullets" in e:
                e["bullets"] = [t for t in (clean(b, f"{sec}.{i}") for b in e["bullets"]) if t]
            if sec == "education" and e.get("note"):
                e["note"] = clean(e["note"], f"{sec}.{i}")
            kept.append(e)
        cv[sec] = kept
    life = extract_skills(corpus_text, implied=False)
    groups = []
    for g in cv.get("skills") or []:
        items = []
        for item in g.get("items") or []:
            keys = specific_skills(item)
            if (keys and keys <= life) or corpus.has_phrase(item):
                items.append(item)
            else:
                dropped.append({"bolum": "skills", "metin": item[:100], "neden": ["Hayat Belgesinde yok"]})
        if items:
            groups.append({"group": g.get("group", ""), "items": items})
    cv["skills"] = groups
    cv["extras"] = [x for x in ({"label": x["label"], "text": clean(x["text"], "ek")}
                                for x in cv.get("extras") or []) if x["text"]]
    return cv, dropped


def insert_ready_packet(job, *, lang: str, cv: dict, cover_letter: str, removed: list,
                        cv_path: str, cv_info: dict, warnings: list[str]) -> str:
    """ATS hattında hazır paket yazan genel fonksiyon yok: ince sarmalayıcı. Yeni paket satırı
    (status ready, kaynak Claude) ekler; get_packet_for_job en yenisini döndürür."""
    from datetime import datetime, timezone

    from app.apply import packets
    from app.platform.db import connect

    packets.init()
    pid = uuid.uuid4().hex[:12]
    now = datetime.now(timezone.utc).isoformat()
    with connect() as c:
        c.execute("INSERT INTO packets (id, job_id, status, company, title, apply_url, warnings, "
                  "company_duplicate, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                  (pid, job.id, "generating", job.company, job.title, job.apply_url or job.url,
                   json.dumps(warnings, ensure_ascii=False), "[]", now, now))
    packets._update(pid, status="ready", lang=lang, cv=cv, cv_info=cv_info, cv_path=cv_path,
                    cover_letter=cover_letter, answers=[], removed=removed, error="")
    return pid
