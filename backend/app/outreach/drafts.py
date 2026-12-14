"""İK maili ve LinkedIn bağlantı notu taslakları (onay kuyruğuna 'draft' olarak düşer)."""

from __future__ import annotations

import logging
import re
from pathlib import Path

from app.email.checks import address_warnings, name_tokens
from app.email.history import blocked_reason
from app.outreach import store

log = logging.getLogger(__name__)

NOTE_LIMIT = 300
MAX_INVITES_PER_JOB = 2
NOTE_QUOTA_WARNING = ("LinkedIn ücretsiz hesapta not hakkı bitmiş olabilir. Notsuz davet seçeneğini "
                      "açarsanız davet notsuz gider.")

SYSTEM_MAIL = (
    "Bir iş başvurusu için işe alım/İK kişisine kısa bir mail yazıyorsun. Gönderen kullanıcının kendisi. "
    "Metin 90-130 kelime, düz, samimi ve somut olsun. İlk cümlede kim olduğunu ve hangi rolü istediğini "
    "söyle. Aynı olguyu iki kez söyleme. Verilen cover letter'daki olgulardan türet; yeni "
    "olgu ekleme. CV'nin ekte olduğunu söyle. Selamlama ve kapanış ekle. Kalıp ve abartılı ifadelerden kaçın."
)
SYSTEM_NOTE = (
    f"LinkedIn bağlantı isteği notu yazıyorsun. En fazla {NOTE_LIMIT} karakter, 1-3 kısa cümle, "
    "kendini tanıt ve ilana değin. Yeni olgu ekleme, link koyma."
)
MAIL_SCHEMA = {"type": "object", "required": ["subject", "body"],
               "properties": {"subject": {"type": "string"}, "body": {"type": "string"}}}
NOTE_SCHEMA = {"type": "object", "required": ["note"], "properties": {"note": {"type": "string"}}}


def _packets():
    try:
        from app.apply import packets
        return packets
    except Exception:  # apply henüz yazılmamış olabilir
        return None


def company_key(name: str) -> str:
    return "-".join(name_tokens(name)) or re.sub(r"\W+", "-", (name or "").lower()).strip("-")


def detect_lang(job, packet: dict | None) -> str:
    if packet and packet.get("lang"):
        return packet["lang"]
    text = f"{job.title} {(job.description or '')[:400]}"
    return "tr" if re.search(r"[çğıöşüÇĞİÖŞÜ]|\b(ve|için|deneyim|aranıyor)\b", text) else "en"


def trim_note(text: str, limit: int = NOTE_LIMIT) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    if len(text) <= limit:
        return text
    cut = text[:limit]
    ends = [m.end() for m in re.finditer(r"[.!?](?=\s|$)", cut)]
    return cut[:ends[-1]].strip() if ends else ""


async def _finalize(text: str, kind_lang: str, context: str) -> tuple[str, bool]:
    from app.ai.grounding import finalize_text
    out = await finalize_text(text, "outreach", kind_lang, context=context)
    return (out.get("text") or "").strip(), bool(out.get("passed"))


def _job_context(job) -> str:
    return f"{job.title} - {job.company}\n{(job.description or '')[:3000]}"


async def write_mail(job, contact: dict, packet: dict | None, lang: str, run_task=None) -> tuple[str, str, bool]:
    from app.ai.router import run_task as default_run
    run_task = run_task or default_run
    who = contact.get("name") or "işe alım ekibi"
    prompt = (f"İlan: {job.title} / {job.company}\nDil: {lang}\nAlıcı: {who} {contact.get('title', '')}\n"
              f"Cover letter (kaynak):\n{(packet or {}).get('cover_letter') or '(yok)'}\n"
              f"İlan metni:\n{(job.description or '')[:2500]}")
    data = await run_task("outreach", SYSTEM_MAIL, prompt, MAIL_SCHEMA, lang=lang,
                          knowledge_query=f"{job.title}\n{(job.description or '')[:1500]}")
    data = data if isinstance(data, dict) else {}
    ctx = _job_context(job)
    body, ok = await _finalize(data.get("body", ""), lang, ctx)
    subject, _ = await _finalize(data.get("subject", ""), lang, ctx)
    subject = (subject.splitlines() or [""])[0][:120] or (f"Başvuru: {job.title}" if lang == "tr" else f"Application: {job.title}")
    return subject, body, ok


async def write_note(job, contact: dict, lang: str, run_task=None) -> tuple[str, bool]:
    from app.ai.router import run_task as default_run
    run_task = run_task or default_run
    prompt = (f"İlan: {job.title} / {job.company}\nDil: {lang}\nKişi: {contact.get('name', '')} {contact.get('title', '')}\n"
              f"İlan metni:\n{(job.description or '')[:1500]}")
    ctx = _job_context(job)
    for _ in range(2):
        data = await run_task("outreach", SYSTEM_NOTE, prompt, NOTE_SCHEMA, lang=lang,
                              knowledge_query=f"{job.title}\n{(job.description or '')[:800]}")
        text, ok = await _finalize((data or {}).get("note", "") if isinstance(data, dict) else "", lang, ctx)
        note = trim_note(text)
        if note:
            return note, ok
        prompt += f"\nÖnceki deneme {NOTE_LIMIT} karakteri aştı; daha kısa yaz."
    return "", False


def eligible(job, threshold: int) -> str | None:
    """Uygun değilse nedeni (Türkçe), uygunsa None."""
    ev = job.ai_eval or {}
    score = ev.get("score")
    if score is None:
        return "İlan henüz yapay zekayla değerlendirilmemiş."
    if ev.get("decision") == "skip":
        return "Değerlendirme kararı 'atla'."
    if score < threshold:
        return f"Puan ({score}) outreach eşiğinin ({threshold}) altında."
    if getattr(job.status, "value", job.status) in ("skipped", "rejected"):
        return "İlan elendi."
    return None


async def draft_for_job(job, *, ensure_packet: bool = False, force: bool = False, find=None,
                        run_task=None, outbox_dir: Path | None = None) -> dict:
    """Bir ilan için taslak üretir. {"created": [ids], "skipped": [nedenler], "notes": [...]}"""
    from app.config import settings
    from app.outreach import finder
    from app.platform.settings import get_setting

    out = {"created": [], "skipped": [], "notes": [], "contacts": 0}
    threshold = int(get_setting("outreach_threshold", 70))
    if not force and (why := eligible(job, threshold)):
        out["skipped"].append(why)
        return out
    outbox_dir = outbox_dir or Path(settings.DATA_DIR) / "outbox"

    packet = None
    pk = _packets()
    if pk is not None:
        try:
            packet = await pk.ensure_packet(job.id) if ensure_packet else pk.get_packet_for_job(job.id)
        except Exception as exc:
            out["notes"].append(f"Paket alınamadı: {exc}")
    lang = detect_lang(job, packet)

    contacts = store.load_contacts(job.id)
    if not contacts and not store.get_state(f"found:{job.id}"):
        res = await (find or finder.find_contacts)(job)
        out["notes"] += res["notes"]
        store.save_contacts(job.id, res["contacts"])
        contacts = store.load_contacts(job.id)
        if res.get("login_wall"):
            store.set_state("linkedin_login_wall", {"at": store.now_iso()})
        if not (res.get("browser_busy") or res.get("login_wall")):
            store.set_state(f"found:{job.id}", store.now_iso())
        elif not contacts:
            out["skipped"].append("İK araması tamamlanamadı; sonra tekrar denenecek.")
            return out
    out["contacts"] = len(contacts)
    ckey = company_key(job.company)
    base = {"job_id": job.id, "job_title": job.title, "company": job.company, "company_key": ckey, "lang": lang}

    # --- mail: en iyi tek adres ---
    from app.scraping.contact_finder import email_rank
    emails = sorted((c for c in contacts if c["email"]), key=lambda c: email_rank(c["email"]))
    cv = (packet or {}).get("cv_path") or ""
    if not emails:
        out["skipped"].append("Mail adresi bulunamadı (tahmini adres üretilmez).")
    elif not cv or not Path(cv).exists():
        out["skipped"].append("İlana özel CV paketi yok; mail taslağı açılmadı (önce paket üretin).")
    else:
        for c in emails:
            addr = c["email"]
            why = (blocked_reason(outbox_dir, c["tk_company_id"] or f"outreach:{ckey}", addr)
                   or store.duplicate_exists("email", address=addr, company_key=ckey))
            if not why and c["tk_company_id"]:
                why = _tk_status_block(c["tk_company_id"])
            if why:
                out["skipped"].append(why)
                continue
            subject, body, ok = await write_mail(job, c, packet, lang, run_task)
            if not body:
                out["skipped"].append("Mail metni doğrulamadan geçemedi.")
                break
            warnings = address_warnings(addr, job.company, c.get("website"))
            if not ok:
                warnings.append("Doğrulayıcı bazı cümleleri düzeltti ya da çıkardı; metni gözden geçirin.")
            iid = store.create_item({**base, "type": "email", "to_addr": addr, "contact_name": c["name"],
                                     "contact_title": c["title"], "tk_company_id": c["tk_company_id"],
                                     "subject": subject, "body": body, "attachment": cv, "warnings": warnings,
                                     "dedupe_key": f"email:{addr}"})
            if iid:
                out["created"].append(iid)
            break

    # --- LinkedIn daveti: en çok iki kişi (sunucuda LinkedIn oturumu yoksa hiç üretilmez) ---
    from app.live.sites import INVITES_OFF, linkedin_server_enabled

    if not linkedin_server_enabled():
        out["skipped"].append(INVITES_OFF)
        return out
    people = [c for c in contacts if c["profile_url"]]
    people.sort(key=lambda c: c["kind"] != "hiring_team")
    made = 0
    for c in people:
        if made >= MAX_INVITES_PER_JOB:
            break
        if store.duplicate_exists("linkedin_invite", profile_url=c["profile_url"]):
            continue
        note, ok = await write_note(job, c, lang, run_task)
        warnings = [] if note else ["Not üretilemedi; davet notsuz gidecek."]
        if note and not ok:
            warnings.append("Doğrulayıcı notu düzeltti; gözden geçirin.")
        iid = store.create_item({**base, "type": "linkedin_invite", "profile_url": c["profile_url"],
                                 "contact_name": c["name"], "contact_title": c["title"], "body": note,
                                 "without_note": not note, "warnings": warnings,
                                 "dedupe_key": f"invite:{c['profile_url']}"})
        if iid:
            out["created"].append(iid)
            made += 1
    if not people:
        out["skipped"].append("LinkedIn'de İK kişisi bulunamadı.")
    return out


def _tk_status_block(tk_id: str) -> str | None:
    import sqlite3
    from app.platform.db import default_db_path
    try:
        conn = sqlite3.connect(default_db_path())
        r = conn.execute("SELECT application_status FROM companies WHERE id=?", (tk_id,)).fetchone()
        conn.close()
    except sqlite3.Error:
        return None
    if r and r[0] and r[0] != "not_applied":
        return f"Teknokent kaydında bu şirketin durumu '{r[0]}'; tekrar mail yazılmaz."
    return None


async def draft_pending_jobs(job_store, limit: int = 10, **kw) -> dict:
    """Eşik üstündeki, henüz taslağı olmayan ilanlar için taslak (zamanlanmış iş)."""
    from app.platform.settings import get_setting
    threshold = int(get_setting("outreach_threshold", 70))
    jobs, _ = await job_store.list(limit=300)
    done = 0
    summary = {"jobs": 0, "created": 0}
    for job in jobs:
        if done >= limit:
            break
        if eligible(job, threshold) or store.get_state(f"drafted:{job.id}"):
            continue
        try:
            res = await draft_for_job(job, **kw)
        except Exception:
            log.exception("Taslak üretilemedi: %s", job.id)
            continue
        done += 1
        summary["jobs"] += 1
        summary["created"] += len(res["created"])
        if not any("sonra tekrar" in s for s in res["skipped"]) and "İlana özel CV paketi yok" not in " ".join(res["skipped"]):
            store.set_state(f"drafted:{job.id}", store.now_iso())
    return summary
