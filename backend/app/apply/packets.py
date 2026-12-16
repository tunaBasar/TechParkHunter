"""Başvuru paketleri: tablo, arka plan üretimi, düzenleme, başvuru işaretleme.

Diğer hatlara arayüz:
- `get_packet_for_job(job_id) -> dict | None`
- `async ensure_packet(job_id) -> dict`
Paket sözlüğü: {id, job_id, status, lang, cv_path, cover_letter, answers, company,
title, created_at, applied_at, ...}.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

from app.ats.engine import fold
from app.platform import db as platform_db
from app.platform.db import connect

log = logging.getLogger(__name__)

CREATE_SQL = """
CREATE TABLE IF NOT EXISTS packets (
    id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'generating',
    lang TEXT DEFAULT '',
    cv_path TEXT DEFAULT '',
    cv_json TEXT DEFAULT '{}',
    cv_info TEXT DEFAULT '{}',
    cover_letter TEXT DEFAULT '',
    answers TEXT DEFAULT '[]',
    removed TEXT DEFAULT '[]',
    rewrites TEXT DEFAULT '[]',
    warnings TEXT DEFAULT '[]',
    edit_warnings TEXT DEFAULT '[]',
    company TEXT DEFAULT '',
    title TEXT DEFAULT '',
    apply_url TEXT DEFAULT '',
    error TEXT DEFAULT '',
    company_duplicate TEXT DEFAULT '[]',
    user_edited INTEGER DEFAULT 0,
    created_at TEXT,
    updated_at TEXT,
    applied_at TEXT
);
"""

JSON_COLS = {"cv_json": "cv", "cv_info": "cv_info", "answers": "answers", "removed": "removed",
             "rewrites": "rewrites",
             "warnings": "warnings", "edit_warnings": "edit_warnings",
             "company_duplicate": "company_duplicate"}

_tasks: dict[str, asyncio.Task] = {}
_hook_registered = False


class AlreadyApplied(RuntimeError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def init() -> None:
    global _hook_registered
    with connect() as c:
        c.execute(CREATE_SQL)
        c.execute("CREATE INDEX IF NOT EXISTS idx_packets_job ON packets(job_id)")
        cols = {r[1] for r in c.execute("PRAGMA table_info(packets)")}
        if "rewrites" not in cols:  # eski tablo
            c.execute("ALTER TABLE packets ADD COLUMN rewrites TEXT DEFAULT '[]'")
    if not _hook_registered:
        from app.platform.retention import register_sent_hook

        register_sent_hook(is_sent_cv)
        _hook_registered = True


def packets_dir() -> Path:
    return platform_db.default_data_dir() / "applications" / "packets"


def _row(r) -> dict:
    d = dict(r)
    for col, key in JSON_COLS.items():
        d[key] = json.loads(d.pop(col) or ("[]" if col not in ("cv_json", "cv_info") else "{}"))
    d["user_edited"] = bool(d.get("user_edited"))
    d["cv_url"] = f"/api/packets/{d['id']}/cv.pdf" if d.get("cv_path") else ""
    return d


def get_packet(packet_id: str) -> dict | None:
    init()
    with connect() as c:
        r = c.execute("SELECT * FROM packets WHERE id=?", (packet_id,)).fetchone()
    return _row(r) if r else None


def get_packet_for_job(job_id: str) -> dict | None:
    """İlanın son paketi; yoksa None."""
    init()
    with connect() as c:
        r = c.execute("SELECT * FROM packets WHERE job_id=? ORDER BY created_at DESC LIMIT 1",
                      (job_id,)).fetchone()
    return _row(r) if r else None


def _update(packet_id: str, **fields) -> None:
    sets, vals = [], []
    for k, v in fields.items():
        col = next((c for c, key in JSON_COLS.items() if key == k), k)
        sets.append(f"{col}=?")
        vals.append(json.dumps(v, ensure_ascii=False) if col in JSON_COLS else v)
    sets.append("updated_at=?")
    vals.append(_now())
    with connect() as c:
        c.execute(f"UPDATE packets SET {', '.join(sets)} WHERE id=?", [*vals, packet_id])


async def _aupdate(packet_id: str, **fields) -> None:
    """Async yollardan yazım: bloklayan sqlite3 çağrısı olay döngüsünü tutmasın. Döngü tıkanırsa
    aiosqlite'ın açık işlemi (execute ile commit arası) kilidi bırakamaz ve yazma 15 sn bekler."""
    await asyncio.to_thread(_update, packet_id, **fields)


def is_sent_cv(path: Path) -> bool:
    """Retention kancası: başvurulmuş paketin CV'si silinmez."""
    try:
        with connect() as c:
            c.execute(CREATE_SQL)
            r = c.execute("SELECT 1 FROM packets WHERE (cv_path=? OR id=?) AND applied_at IS NOT NULL AND applied_at != ''",
                          (str(Path(path)), Path(path).stem)).fetchone()
        return bool(r)
    except Exception:
        return True  # emin değilsek silme


# --- Mükerrer başvuru denetimi ------------------------------------------------

_LEGAL = r"\b(a\.?s|anonim sirketi|ltd|limited|sti|sirketi|inc|llc|gmbh|corp|corporation|co|bv|plc|sa|ag|teknoloji(leri)?|technologies|technology|yazilim|software|bilisim|san|tic|ve)\b"


def normalize_company(name: str) -> str:
    t = fold(name or "").replace(".", "")
    t = re.sub(r"[^\w\s]", " ", t)
    t = re.sub(_LEGAL, " ", t)
    return re.sub(r"\s+", " ", t).strip()


def job_ref(job_id: str) -> str:
    return f"job:{job_id}"


def company_history(company: str, exclude_ref: str = "") -> list[dict]:
    """Aynı şirkete önceki başvurular (başvuru geçmişi + teknokent şirketleri)."""
    key = normalize_company(company)
    if not key:
        return []
    from app.platform.applications import list_applications

    out = []
    for a in list_applications():
        if a.get("source_ref") == exclude_ref:
            continue
        if normalize_company(a.get("company", "")) == key:
            out.append({"source": "applications", "company": a["company"], "position": a.get("position", ""),
                        "applied_at": a.get("applied_at", ""), "status": a.get("status", "")})
    try:
        with connect() as c:
            rows = c.execute("SELECT name, application_status, updated_at FROM companies "
                             "WHERE application_status IS NOT NULL AND application_status != 'not_applied'").fetchall()
        for r in rows:
            if normalize_company(r["name"]) == key:
                out.append({"source": "companies", "company": r["name"], "position": "",
                            "applied_at": (r["updated_at"] or "")[:10], "status": r["application_status"]})
    except Exception:
        pass  # companies tablosu yoksa
    return out


def already_applied_job(job_id: str, job=None) -> bool:
    if job is not None and getattr(job.status, "value", job.status) == "applied":
        return True
    init()
    with connect() as c:
        r = c.execute("SELECT 1 FROM packets WHERE job_id=? AND applied_at IS NOT NULL AND applied_at != ''",
                      (job_id,)).fetchone()
    if r:
        return True
    from app.platform.applications import list_applications

    return any(a.get("source_ref") == job_ref(job_id) for a in list_applications())


# --- İlan erişimi --------------------------------------------------------------

_store_override = None


def set_job_store(store) -> None:
    global _store_override
    _store_override = store


def job_store():
    if _store_override is not None:
        return _store_override
    from app.jobs.models import JobStore

    return JobStore(platform_db.default_db_path())


# --- Üretim ----------------------------------------------------------------------

async def _generate(packet_id: str, job, include_cover_letter: bool = True) -> None:
    from app.apply import generate
    from app.apply.applicant import full_name, get_applicant
    from app.apply.cvpdf import render_packet_pdf

    try:
        applicant = get_applicant()
        lang_hint = generate.detect_lang(f"{job.title}\n{job.description}")
        ctx = _ats_ctx()
        ats = _fresh_ats(ctx, job)
        # Zorunlu girdi: eklenebilirler + temel CV'nin zaten eşleşen becerileri (yazım düşürmesin).
        addable = list((ats.get("potential") or {}).get("addable") or [])
        addable += [k for k in (ats.get("base") or {}).get("matched") or [] if k not in addable]
        cv, lang, removed, ai_calls = await generate.generate_cv(job, lang_hint, addable=addable)
        cover, r2 = "", []
        if include_cover_letter:  # partide ön yazı peşin üretilmez (cover_letter_for_job ile ayrıca)
            cover, r2 = await generate.generate_cover_letter(
                job, lang, (applicant.get("cv_display_name") or "").strip() or full_name(applicant))
        answers, r3 = await generate.generate_answers(job, lang)
        out = packets_dir() / f"{packet_id}.pdf"
        info = await render_packet_pdf(cv, applicant, lang, out)
        warnings = []
        if not applicant.get("email") or not full_name(applicant):
            warnings.append("Başvuran bilgileri eksik (ad/e-posta). Ben > Başvuran bilgileri.")
        if not info.get("fits_one_page"):
            warnings.append("CV tek sayfaya sığmadı.")
        await _aupdate(packet_id, status="ready", lang=lang, cv=cv, cv_info=info, cv_path=str(out),
                cover_letter=cover, answers=answers,
                removed=[x for x in removed + r2 + r3 if x.get("kind") != "rewrite"],
                rewrites=[x for x in removed + r2 + r3 if x.get("kind") == "rewrite"],
                warnings=warnings + get_packet(packet_id)["warnings"], error="")
        await _store_packet_score(ctx, job, ats, cv, applicant, ai_calls)
        if getattr(job.status, "value", job.status) in ("new", "shortlisted"):
            await job_store().update(job.id, {"status": "packet_ready"})
    except Exception as exc:
        log.exception("Paket üretilemedi")
        msg = str(exc)
        from app.ai.providers.base import ProviderNotConfigured

        if isinstance(exc, ProviderNotConfigured):
            msg = f"Yapay zeka sağlayıcısı atanmamış: {exc}"
        await _aupdate(packet_id, status="failed", error=msg[:500])


def _ats_ctx():
    """Puanlama bağlamı (envanter yoksa None: paket puansız kalır)."""
    from app.config import settings
    from app.jobs.service import cv_context

    try:
        if not Path(settings.CV_INVENTORY_PATH).exists():
            return None
        return cv_context(settings.CV_INVENTORY_PATH)
    except Exception:  # noqa: BLE001  bozuk envanter paketi durdurmaz
        log.warning("ATS bağlamı kurulamadı; paket puansız")
        return None


def _fresh_ats(ctx, job) -> dict:
    from app.jobs.service import job_text, score_text

    if ctx is None:
        return dict(job.ats or {})
    return score_text(ctx, job_text(job), title=job.title, location=job.location)


async def _store_packet_score(ctx, job, ats: dict, cv: dict, applicant: dict, ai_calls: int) -> dict | None:
    """Gönderilecek CV metnini puanlar ve ilana ats.packet + ats_score yazar (0 token)."""
    if ctx is None:
        return None
    from app.apply.generate import cv_text
    from app.jobs.service import ats_score_of, score_packet_text

    try:
        name = (applicant or {}).get("cv_display_name") or ""
        packet = score_packet_text(ctx, job, cv_text(cv, {"name": name}), ai_calls, ats=ats)
        ats = {**ats, "packet": packet}
        await job_store().update(job.id, {"ats": ats, "ats_score": ats_score_of(ats)})
        return packet
    except Exception:  # noqa: BLE001  puan yazılamazsa paket yine hazır
        log.exception("Paket ATS puanı yazılamadı")
        return None


async def start_packet(job_id: str, *, force: bool = False, include_cover_letter: bool = True) -> dict:
    """Paket üretimini arka planda başlatır; hemen `generating` durumundaki paketi döner.
    include_cover_letter=False: toplu başvuru, ön yazı üretilmez (boş kalır)."""
    init()
    from app.ai.providers.registry import get_registry

    limited = get_registry().limit_for_task("cv")
    if limited:
        raise limited
    job = await job_store().get(job_id)
    if job is None:
        raise LookupError("İlan bulunamadı.")
    if already_applied_job(job_id, job):
        raise AlreadyApplied("Bu ilana zaten başvuruldu.")
    cur = get_packet_for_job(job_id)
    if cur and cur["status"] == "generating" and cur["id"] in _tasks and not _tasks[cur["id"]].done():
        return cur
    if cur and cur["status"] == "ready" and not force:
        return cur
    dup = company_history(job.company, exclude_ref=job_ref(job_id))
    warnings = []
    if dup:
        warnings.append(f"{job.company} şirketine daha önce başvurulmuş ({len(dup)} kayıt). "
                        "Doldurma için açık onay gerekir.")
    pid = uuid.uuid4().hex[:12]
    now = _now()
    def _insert() -> None:
        with connect() as c:
            c.execute("INSERT INTO packets (id, job_id, status, company, title, apply_url, warnings, "
                      "company_duplicate, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                      (pid, job_id, "generating", job.company, job.title, job.apply_url or job.url,
                       json.dumps(warnings, ensure_ascii=False), json.dumps(dup, ensure_ascii=False), now, now))

    await asyncio.to_thread(_insert)  # döngüyü bloklayan yazım aiosqlite işlemiyle kilitlenirdi
    _tasks[pid] = asyncio.create_task(
        _generate(pid, job) if include_cover_letter else _generate(pid, job, include_cover_letter=False))
    return get_packet(pid)


# --- Yalnız ön yazı (toplu başvuruda zorunlu ön yazı alanı: "Ön yazı yaz") ------------------------

_cl_tasks: dict[str, dict[str, asyncio.Task]] = {}  # kullanıcı anahtarı -> {paket id: ön yazı görevi}


class NoPacket(LookupError):
    pass


def _user_key() -> str:
    return str(platform_db.default_db_path())


async def cover_letter_for_job(job_id: str) -> dict:
    """İlanın mevcut paketine yalnız cover_letter görevini çalıştırıp ön yazıyı ekler, paketi döner.
    ProviderLimited / ProviderNotConfigured çağırana gider. stop_cover_letters ile kesilir."""
    init()
    from app.ai.providers.registry import get_registry
    from app.apply import generate
    from app.apply.applicant import full_name, get_applicant

    limited = get_registry().limit_for_task("cover_letter")
    if limited:
        raise limited
    job = await job_store().get(job_id)
    if job is None:
        raise LookupError("İlan bulunamadı.")
    p = get_packet_for_job(job_id)
    if p is None or p["status"] not in ("ready", "applied"):
        raise NoPacket("Bu ilan için hazır paket yok.")
    if p.get("cover_letter"):
        return p
    tasks = _cl_tasks.setdefault(_user_key(), {})
    t = tasks.get(p["id"])
    if t is None or t.done():
        applicant = get_applicant()
        lang = p.get("lang") or generate.detect_lang(f"{job.title}\n{job.description}")
        name = (applicant.get("cv_display_name") or "").strip() or full_name(applicant)
        t = tasks[p["id"]] = asyncio.create_task(generate.generate_cover_letter(job, lang, name))
    try:
        cover, r2 = await asyncio.shield(t)
    finally:
        if t.done() and tasks.get(p["id"]) is t:
            tasks.pop(p["id"], None)
    cur = get_packet(p["id"]) or p
    await _aupdate(p["id"], cover_letter=cover,
            removed=cur["removed"] + [x for x in r2 if x.get("kind") != "rewrite"],
            rewrites=cur["rewrites"] + [x for x in r2 if x.get("kind") == "rewrite"])
    return get_packet(p["id"])


def stop_cover_letters() -> bool:
    """POST /api/ai/stop kancası: bu kullanıcının süren ön yazı üretimlerini keser."""
    stopped = False
    for t in list(_cl_tasks.pop(_user_key(), {}).values()):
        if not t.done():
            t.cancel()
            stopped = True
    return stopped


async def wait_packet(packet_id: str, timeout: float = 900) -> dict:
    t = _tasks.get(packet_id)
    if t is not None:
        await asyncio.wait_for(asyncio.shield(t), timeout)
    else:
        loop = asyncio.get_running_loop()
        end = loop.time() + timeout
        while (p := get_packet(packet_id)) and p["status"] == "generating" and loop.time() < end:
            await asyncio.sleep(2)
    return get_packet(packet_id)


async def ensure_packet(job_id: str) -> dict:
    """Paket yoksa üretir, bitene kadar bekler (ready ya da failed döner)."""
    p = get_packet_for_job(job_id)
    if p and p["status"] == "ready":
        return p
    if not p or p["status"] == "failed" or (p["status"] == "generating" and p["id"] not in _tasks):
        p = await start_packet(job_id, force=True)
    return await wait_packet(p["id"])


def patch_packet(packet_id: str, cover_letter: str | None = None, answers: list | None = None) -> dict:
    from app.apply.generate import edit_warnings

    p = get_packet(packet_id)
    if p is None:
        raise LookupError("Paket bulunamadı.")
    fields: dict = {"user_edited": 1}
    warns = []
    if cover_letter is not None:
        fields["cover_letter"] = cover_letter
        warns += edit_warnings(cover_letter)
    if answers is not None:
        clean = [{"key": str(a.get("key", "")), "question": str(a.get("question", "")),
                  "answer": str(a.get("answer", "")), "source": a.get("source", "user")} for a in answers]
        fields["answers"] = clean
        for a in clean:
            if a["source"] != "profile":
                warns += edit_warnings(a["answer"])
    fields["edit_warnings"] = warns
    _update(packet_id, **fields)
    return get_packet(packet_id)


async def mark_applied(packet_id: str, *, via: str = "manual", channel: str | None = None,
                       notes: str | None = None) -> dict:
    """Paketi başvuruldu yapar, ilanı applied'a çeker, başvuru geçmişine yazar, bildirir."""
    from app.platform.applications import insert_records
    from app.platform.notifications import send_push

    p = get_packet(packet_id)
    if p is None:
        raise LookupError("Paket bulunamadı.")
    if p.get("applied_at"):
        return p
    now = _now()
    await _aupdate(packet_id, status="applied", applied_at=now)
    job = None
    try:
        job = await job_store().get(p["job_id"])
        await job_store().update(p["job_id"], {"status": "applied"})
    except Exception:
        log.exception("İlan durumu güncellenemedi")
    await asyncio.to_thread(insert_records, [{"company": p["company"], "position": p["title"],
                     "channel": channel or getattr(job, "source", "") or "form", "location": getattr(job, "location", "") or "",
                     "applied_at": now[:10], "status": "başvuruldu",
                     "notes": notes or f"TechParkHunter paketi ({'otomatik algılandı' if via == 'auto' else 'elle bildirildi'})",
                     "source_ref": job_ref(p["job_id"]), "cv_path": p.get("cv_path", "")}])
    try:
        await asyncio.to_thread(send_push, "Başvuru kaydedildi", f"{p['company']} · {p['title']}",
                                f"/ilan/{p['job_id']}")
    except Exception:
        log.warning("Push gönderilemedi")
    return get_packet(packet_id)


def list_packets(limit: int = 100) -> list[dict]:
    init()
    with connect() as c:
        rows = c.execute("SELECT * FROM packets ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
    return [_row(r) for r in rows]
