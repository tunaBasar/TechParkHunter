"""Doldurma motoru için sunucu tarafı: kayıtlı cevaplar, cevap çözümleme, gözlenen başvuru.

Kaynak sırası: kayıtlı cevap -> paket cevabı -> yapay zeka -> yok. Dayanaksız cevap null.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from datetime import datetime, timezone

from app.apply import applicant as applicant_mod
from app.apply import packets as pk
from app.apply.safety import is_eeo, is_sensitive
from app.ats.engine import fold
from app.platform.db import connect

log = logging.getLogger(__name__)

MAX_QUESTIONS = 30
MAX_SAVED = 500
MAX_VALUE = 5000

CREATE_SAVED = """
CREATE TABLE IF NOT EXISTS saved_answers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    qkey TEXT NOT NULL UNIQUE,
    question TEXT NOT NULL,
    value TEXT NOT NULL,
    created_at TEXT,
    updated_at TEXT
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalize_question(text: str) -> str:
    t = fold(text or "").lower()
    t = re.sub(r"\(\s*(required|zorunlu|optional|istege bagli)\s*\)", " ", t)
    t = re.sub(r"[^\w\s]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


_SENSITIVE_RX = re.compile(
    r"sifre|parola|password|passcode|\btckn\b|\bt c\b|\btc\b|kimlik (no|num)|\bkimlik\b|national id|"
    r"identity num|social security|\bssn\b|\bpin\b")


def question_is_sensitive(text: str) -> bool:
    return is_sensitive({"label": text or ""}) or bool(_SENSITIVE_RX.search(normalize_question(text)))


# --- Profil ------------------------------------------------------------------------

def fill_profile() -> dict:
    a = applicant_mod.get_applicant()
    return {**a, "full_name": applicant_mod.full_name(a)}


# --- Kayıtlı cevaplar ------------------------------------------------------------------

def _saved_init(c) -> None:
    c.execute(CREATE_SAVED)


def _saved_row(r) -> dict:
    return {"id": r["id"], "question": r["question"], "value": r["value"]}


def list_saved() -> list[dict]:
    with connect() as c:
        _saved_init(c)
        rows = c.execute("SELECT * FROM saved_answers ORDER BY updated_at DESC, id DESC").fetchall()
    return [_saved_row(r) for r in rows]


def upsert_saved(items: list[dict]) -> tuple[list[dict], list[dict]]:
    """(kaydedilenler, reddedilenler). Şifre/TC benzeri sorular ve boş değerler reddedilir."""
    saved, rejected = [], []
    now = _now()
    with connect() as c:
        _saved_init(c)
        for it in items:
            q, v = str(it.get("question") or "").strip(), str(it.get("value") or "").strip()
            key = normalize_question(q)
            if not key:
                rejected.append({"question": q, "reason": "empty_question"})
            elif question_is_sensitive(q):
                rejected.append({"question": q, "reason": "sensitive"})
            elif not v or len(v) > MAX_VALUE:
                rejected.append({"question": q, "reason": "bad_value"})
            else:
                exists = c.execute("SELECT 1 FROM saved_answers WHERE qkey=?", (key,)).fetchone()
                if not exists and c.execute("SELECT COUNT(*) FROM saved_answers").fetchone()[0] >= MAX_SAVED:
                    rejected.append({"question": q, "reason": "limit"})
                    continue
                c.execute("INSERT INTO saved_answers (qkey, question, value, created_at, updated_at) "
                          "VALUES (?,?,?,?,?) ON CONFLICT(qkey) DO UPDATE SET question=excluded.question, "
                          "value=excluded.value, updated_at=excluded.updated_at", (key, q, v, now, now))
                saved.append(_saved_row(c.execute("SELECT * FROM saved_answers WHERE qkey=?", (key,)).fetchone()))
    return saved, rejected


def patch_saved(sid: int, value: str) -> dict | None:
    v = (value or "").strip()
    with connect() as c:
        _saved_init(c)
        if not c.execute("SELECT 1 FROM saved_answers WHERE id=?", (sid,)).fetchone():
            return None
        c.execute("UPDATE saved_answers SET value=?, updated_at=? WHERE id=?", (v, _now(), sid))
        return _saved_row(c.execute("SELECT * FROM saved_answers WHERE id=?", (sid,)).fetchone())


def delete_saved(sid: int) -> bool:
    with connect() as c:
        _saved_init(c)
        return c.execute("DELETE FROM saved_answers WHERE id=?", (sid,)).rowcount > 0


# --- Cevap çözümleme ----------------------------------------------------------------------

# Etiketten paket cevap anahtarına (generate.ANSWER_KEYS) kaba eşleme.
_KEY_HINTS = [
    ("why_company", r"neden bu (sirket|firma)|why (do you want|are you interested|this company)|why .*(join|us)|ilgin"),
    ("about", r"kendini(zi)? tanit|tell us about yourself|about yourself|introduce yourself"),
    ("salary", r"maas|salary|compensation|ucret"),
    ("start_date", r"baslangic|start date|available to start|when can you start|ne zaman baslayabil"),
    ("notice_period", r"ihbar|notice period"),
    ("work_authorization", r"calisma izni|work authori[sz]ation|right to work|visa|sponsorship"),
    ("remote", r"uzaktan|remote|hybrid|hibrit"),
    ("relocation", r"tasin|relocat"),
    ("years_experience", r"yillik deneyim|years of experience|kac yil|how many years"),
    ("how_heard", r"nereden duydun|how did you hear|how did you find"),
]
_COVER_RX = r"cover letter|on yazi|motivasyon|motivation letter"


def _match_option(value: str, options: list[str]) -> str | None:
    nv = normalize_question(value)
    if not nv:
        return None
    for o in options:
        if normalize_question(str(o)) == nv:
            return str(o)
    return None


def _clip(value, options: list[str] | None, q_type: str = ""):
    """Değeri soruya uydurur: seçenekli soruda yalnız seçenek, aksi halde metin; olmazsa None."""
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    if options:
        return _match_option(s, options)
    return s[:MAX_VALUE]


def _packet_answer(q: dict, packet: dict | None) -> str | None:
    if not packet:
        return None
    label = normalize_question(q.get("label") or "")
    if not label:
        return None
    if re.search(_COVER_RX, label) and (packet.get("cover_letter") or "").strip():
        return packet["cover_letter"].strip()
    answers = [a for a in packet.get("answers") or [] if (a.get("answer") or "").strip()]
    for a in answers:
        if normalize_question(a.get("question") or "") == label:
            return a["answer"].strip()
    for key, rx in _KEY_HINTS:
        if re.search(rx, label):
            for a in answers:
                if a.get("key") == key:
                    return a["answer"].strip()
    return None


AI_SCHEMA = {
    "type": "object", "required": ["answers"],
    "properties": {"answers": {"type": "array", "items": {
        "type": "object", "required": ["key", "answer"],
        "properties": {"key": {"type": "string"}, "answer": {"type": ["string", "null"]}}}}},
}
AI_SYSTEM = (
    "Bir başvuru formundaki sorulara, yalnızca Hayat Belgesi ve Arama Profili dayanak göstererek cevap ver. "
    "Dayanağı olmayan her soru için answer değerini null yap; tahmin etme, olgu uydurma. Seçenekli sorularda "
    "cevap seçeneklerden birinin birebir metni olmalı, uygun seçenek yoksa null. Şifre, kimlik numarası ya da "
    "dosya sorularına null ver. Kısa, düz metin yaz. Her soru için verilen key değerini aynen geri döndür."
)


async def resolve_job(job_id: str | None, url: str):
    """job_id ile, yoksa URL eşleşmesiyle ilanı bulur."""
    store = pk.job_store()
    if job_id:
        return await store.get(job_id)
    if not url:
        return None
    from app.jobs.manual import manual_job_id, normalize_url

    for cand in {manual_job_id(url), manual_job_id(normalize_url(url))}:
        j = await store.get(cand)
        if j:
            return j
    return None


# --- /fill/answers koruması: birleştirme, önbellek, iş başına sınır -----------------------------
ANSWERS_CACHE_TTL = 30 * 60
AI_LIMIT_CALLS = 3
AI_LIMIT_WINDOW = 10 * 60
_inflight: dict[str, "asyncio.Future"] = {}
_cache: dict[str, tuple[float, list[dict]]] = {}
_ai_calls: dict[str, list[float]] = {}


class AnswersRateLimited(Exception):
    def __init__(self, retry_after: int):
        super().__init__("rate_limited")
        self.retry_after = max(1, int(retry_after))


def reset_answers_guard() -> None:
    _inflight.clear()
    _cache.clear()
    _ai_calls.clear()


def _user_tag() -> str:
    from app.platform import tenancy

    ctx = tenancy.current_or_none()
    return "legacy" if ctx is None or ctx.legacy else str(ctx.id)


def _job_tag(job_id: str | None, url: str) -> str:
    if job_id:
        return "j:" + job_id
    from app.jobs.manual import normalize_url

    return "u:" + (normalize_url(url) if url else "")


def _qset_key(lang: str | None, questions: list[dict]) -> str:
    norm = sorted(
        [q.get("key") or "", normalize_question(q.get("label") or ""), (q.get("type") or "").lower(),
         [str(o) for o in (q.get("options") or [])]] for q in questions)
    return hashlib.sha1(repr((lang or "", norm)).encode()).hexdigest()


def _ai_budget(tag: str) -> None:
    """İş başına 10 dakikada en çok 3 yapay zeka çağrısı; aşınca AnswersRateLimited, çağrı yok."""
    import time as _t

    now = _t.monotonic()
    hist = [x for x in _ai_calls.get(tag, []) if now - x < AI_LIMIT_WINDOW]
    _ai_calls[tag] = hist
    if len(hist) >= AI_LIMIT_CALLS:
        raise AnswersRateLimited(AI_LIMIT_WINDOW - (now - hist[0]))
    hist.append(now)


async def answer_questions(job_id: str | None, url: str, lang: str | None, questions: list[dict]) -> list[dict]:
    """Aynı kullanıcı + iş + soru kümesi: uçuştaki istek paylaşılır, sonuç 30 dk önbellekte."""
    import time as _t

    tag = _user_tag() + "|" + _job_tag(job_id, url)
    key = tag + "|" + _qset_key(lang, questions)
    hit = _cache.get(key)
    if hit and _t.monotonic() - hit[0] < ANSWERS_CACHE_TTL:
        return [dict(x) for x in hit[1]]
    fut = _inflight.get(key)
    if fut is not None:
        return [dict(x) for x in await asyncio.shield(fut)]
    fut = asyncio.get_running_loop().create_future()
    _inflight[key] = fut
    try:
        used_ai: list[bool] = []
        out = await _answer_questions(job_id, url, lang, questions, tag, used_ai)
        if used_ai:
            _cache[key] = (_t.monotonic(), [dict(x) for x in out])
        fut.set_result(out)
        return out
    except BaseException as exc:
        fut.set_exception(exc)
        fut.exception()  # bekleyen yoksa "never retrieved" uyarısı çıkmasın
        raise
    finally:
        _inflight.pop(key, None)


async def _answer_questions(job_id: str | None, url: str, lang: str | None, questions: list[dict],
                            tag: str = "", used_ai: list | None = None) -> list[dict]:
    job = await resolve_job(job_id, url)
    if job is not None:
        try:  # "Are you currently living in X" gibi sorular ilanın konum şartı sinyali olur
            from app.jobs.location_gate import record_form_signals

            await record_form_signals(job, questions, pk.job_store())
        except Exception:  # noqa: BLE001  sinyal yazılamasa da cevaplama sürer
            log.exception("Form konum sinyali yazılamadı")
    packet = pk.get_packet_for_job(job.id) if job else None
    if packet and packet.get("status") not in ("ready", "applied"):
        packet = None
    saved = {}
    with connect() as c:
        _saved_init(c)
        for r in c.execute("SELECT qkey, value FROM saved_answers"):
            saved[r["qkey"]] = r["value"]

    out: list[dict] = []
    need_ai: list[tuple[int, dict]] = []
    for i, q in enumerate(questions):
        options = [str(o) for o in (q.get("options") or [])] or None
        res = {"key": q["key"], "value": None, "source": "none"}
        out.append(res)
        label = q.get("label") or ""
        if question_is_sensitive(label) or (q.get("type") or "").lower() in ("password", "file"):
            continue
        v = _clip(saved.get(normalize_question(label)), options)
        if v is not None:
            res.update(value=v, source="saved")
            continue
        if is_eeo(label):
            continue  # gönüllü kimlik: yalnız kayıtlı cevap; paket ya da yapay zeka yok
        v = _clip(_packet_answer(q, packet), options)
        if v is not None:
            res.update(value=v, source="packet")
            continue
        need_ai.append((i, q))
    if need_ai:
        if await _ai_answers(out, need_ai, job, lang, tag) and used_ai is not None:
            used_ai.append(True)
    return out


async def _ai_answers(out: list[dict], need: list[tuple[int, dict]], job, lang: str | None, tag: str = "") -> bool:
    """TEK sağlayıcı çağrısı; metin cevapları yalnız kodla denetlenir (validate/yeniden yazım çağrısı yok)."""
    from app.ai.providers.base import ProviderNotConfigured
    from app.ai.router import run_task
    from app.apply.generate import _corpus, _job_context, detect_lang

    lang = lang if lang in ("tr", "en") else (detect_lang(f"{job.title}\n{job.description}") if job else "tr")
    lines = []
    for n, (_i, q) in enumerate(need):
        opts = q.get("options")
        lines.append(f"- key={n}; soru: {q.get('label')}; tür: {q.get('type') or 'text'}; "
                     f"zorunlu: {bool(q.get('required'))}" + (f"; seçenekler: {', '.join(map(str, opts))}" if opts else ""))
    context = _job_context(job) if job else ""
    prompt = (f"{context}\n\n" if context else "") + f"Dil: {lang}\nSORULAR\n" + "\n".join(lines)
    _ai_budget(tag)
    try:
        raw = await run_task("answers", AI_SYSTEM, prompt, AI_SCHEMA, lang=lang,
                             knowledge_query=(job.title if job else None))
    except ProviderNotConfigured:
        _ai_calls.get(tag, [None]).pop()  # sağlayıcı yok: çağrı olmadı
        return False
    except Exception as exc:
        log.warning("Yapay zeka cevapları üretilemedi: %s", type(exc).__name__)
        return False
    by_key = {str(a.get("key")): a.get("answer") for a in (raw or {}).get("answers") or [] if isinstance(a, dict)}
    corpus_text = _corpus()
    for n, (i, q) in enumerate(need):
        ans = by_key.get(str(n))
        options = [str(o) for o in (q.get("options") or [])] or None
        if not isinstance(ans, str) or not ans.strip():
            continue
        if options:
            v = _match_option(ans, options)  # seçenek metni doğrulama gerektirmez
            if v:
                out[i].update(value=v, source="ai")
            continue
        try:
            text = _code_check(ans.strip(), lang, corpus_text)
        except Exception as exc:  # noqa: BLE001
            log.warning("Cevap denetlenemedi: %s", type(exc).__name__)
            continue
        if text:
            out[i].update(value=text[:MAX_VALUE], source="ai")
    return True


def _code_check(text: str, lang: str, corpus_text: str) -> str:
    """Yalnız kod denetimi (app/profiles/prepare.py kalıbı): Hayat Belgesinde dayanağı olmayan ve
    üslup sorunlu cümleler düşer, yakın-yinelenenler ayıklanır. Sağlayıcı çağrısı yok."""
    from app.ai import grounding
    from app.ai.style import check

    text = re.sub(r"\s*—\s*", ", ", (text or "").strip())
    if not text:
        return ""
    corpus = grounding.Corpus(corpus_text or "")
    sentences = grounding.split_sentences(text)
    drop: dict[int, str] = {}
    for i, s in enumerate(sentences):
        hard, _soft, _terms = grounding.deterministic_check(s.text, corpus)
        if hard or check(s.text, lang):
            drop[i] = ""
    out = grounding._rebuild(text, sentences, drop) if drop else text
    out, _dups = grounding.dedupe_sentences(out)
    return out.strip()


# --- Gözlenen başvuru -------------------------------------------------------------------------

async def _ensure_job(job_id: str | None, url: str, company: str, title: str):
    """İlanı bulur; yoksa gözlenen başvurudan hafif bir ilan kaydı açar (kaynak `observed`)."""
    job = await resolve_job(job_id, url)
    if job is not None:
        return job
    from app.jobs.manual import normalize_url
    from app.jobs.models import JobPosting

    norm = normalize_url(url) if url else ""
    basis = norm or f"{company}|{title}"
    ext = hashlib.sha1(basis.encode()).hexdigest()[:16]
    job = JobPosting(source="observed", external_id=ext, url=url or "https://observed.invalid/",
                     title=title or "Başvuru", company=company or "")
    await pk.job_store().upsert([job])
    return job


def _record_for_job(job_id: str) -> dict | None:
    from app.platform.applications import list_applications

    return next((a for a in list_applications() if a.get("source_ref") == pk.job_ref(job_id)), None)


async def observe_application(job_id: str | None, url: str, company: str | None, title: str | None,
                              ats: str | None, evidence: str, via: str) -> dict:
    """İş + paket applied, başvuru geçmişine yazar. Aynı iş tekrar gelirse duplicate."""
    pk.init()
    job = await _ensure_job(job_id, url, (company or "").strip(), (title or "").strip())
    if pk.already_applied_job(job.id, job):
        rec = _record_for_job(job.id)
        _batch_submitted(job.id)
        return {"ok": True, "application_id": rec["id"] if rec else None, "duplicate": True}
    packet = pk.get_packet_for_job(job.id)
    if packet is None:
        pid = hashlib.sha1(f"observed:{job.id}".encode()).hexdigest()[:12]
        now = _now()
        def _insert() -> None:
            with connect() as c:
                c.execute("INSERT OR IGNORE INTO packets (id, job_id, status, company, title, apply_url, "
                          "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
                          (pid, job.id, "ready", (company or job.company or "").strip(),
                           (title or job.title or "").strip(), job.apply_url or job.url, now, now))

        await asyncio.to_thread(_insert)
        packet = pk.get_packet(pid)
    elif company or title:
        pk._update(packet["id"], **{k: v for k, v in (("company", company), ("title", title)) if v})
    notes = f"{via}; kanıt: {evidence}" + (f"; ats: {ats}" if ats else "")
    await pk.mark_applied(packet["id"], via=via, channel=via, notes=notes)
    rec = _record_for_job(job.id)
    _batch_submitted(job.id)
    return {"ok": True, "application_id": rec["id"] if rec else None, "duplicate": False}


def _batch_submitted(job_id: str) -> None:
    """Açık toplu başvurudaki öğeyi `submitted` yapar; hata başvuru kaydını bozmaz."""
    try:
        from app.apply import batches

        batches.mark_submitted(job_id)
    except Exception:  # noqa: BLE001
        log.exception("Toplu başvuru öğesi güncellenemedi")
