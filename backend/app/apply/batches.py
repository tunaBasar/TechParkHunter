"""Toplu başvuru partileri (docs/agents/WORKER_RULES.md "Toplu başvuru").

Kullanıcı başına tek açık parti (kullanıcının kendi DB'sinde). Parti = kullanıcının toplu onay
kaydı (kim, ne zaman, hangi ilanlar). Her ilanın paketi mevcut `packets.start_packet` ile en çok
MAX_PARALLEL eşzamanlı, ileri bakış 1 ile tembel ve ön yazısız üretilir. Gönderim burada yapılmaz: telefon/motor doldurur, gönderim
`POST /api/applications/observed` ile kaydedilir ve öğe `submitted` olur.
"""

from __future__ import annotations

import asyncio
import json
import logging
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from app.apply import packets as pk
from app.platform import db as platform_db
from app.platform.db import connect

log = logging.getLogger(__name__)

MAX_PARALLEL = 2
MAX_SUGGESTED = 20
APPROVAL_TTL = timedelta(hours=24)

# --- Durum geçiş tablosu (tek yer) ------------------------------------------------------------

ITEM_STATES = ("queued", "preparing", "ready", "filling", "needs_user", "submitted", "skipped",
               "failed", "waiting_ai")
TERMINAL = frozenset({"submitted", "skipped", "failed"})
TRANSITIONS: dict[str, frozenset[str]] = {
    "queued": frozenset({"preparing", "waiting_ai", "skipped", "failed", "submitted"}),
    "waiting_ai": frozenset({"queued", "preparing", "skipped", "failed", "submitted"}),
    "preparing": frozenset({"ready", "failed", "waiting_ai", "queued", "skipped", "submitted"}),
    "ready": frozenset({"filling", "needs_user", "skipped", "failed", "submitted"}),
    "filling": frozenset({"ready", "needs_user", "skipped", "failed", "submitted"}),
    "needs_user": frozenset({"filling", "skipped", "failed", "submitted"}),
    "failed": frozenset({"queued", "skipped"}),
    "skipped": frozenset(),
    "submitted": frozenset(),
}
# Telefonun POST .../items/{job_id} ile bildirebildiği durumlar. `submitted` yalnız
# applications/observed ile (başvuru geçmişine kayıt düşsün diye).
PHONE_STATES = frozenset({"filling", "needs_user", "skipped", "failed"})
BATCH_OPEN = ("running", "paused")

# Atlama nedenleri (kısa, Türkçe)
R_APPLIED = "Zaten başvuruldu"
R_COMPANY = "Bu firmaya daha önce başvuruldu"
R_SAME_BATCH = "Aynı firmadan başka ilan seçildi"
R_NO_URL = "Başvuru adresi yok"
R_EMAIL = "E-postayla başvurulur"
R_LINKEDIN = "LinkedIn'de yalnız Easy Apply"
R_LOGIN = "Giriş isteyen site"
R_NOT_FOUND = "İlan bulunamadı"
R_NOT_SUGGESTED = "Uygun değil"
R_CANCELLED = "Parti iptal edildi"
R_STOPPED = "Durduruldu"

LOGIN_HOSTS = ("kariyer.net", "indeed.com", "youthall.com", "secretcv.com", "yenibiris.com", "eleman.net")


class BatchError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail


# --- Tablolar (idempotent göç) ----------------------------------------------------------------

CREATE_SQL = [
    """CREATE TABLE IF NOT EXISTS apply_batches (
        id TEXT PRIMARY KEY,
        status TEXT NOT NULL DEFAULT 'running',
        open INTEGER,
        auto_submit INTEGER NOT NULL DEFAULT 0,
        approved_by TEXT DEFAULT '',
        approved_job_ids TEXT DEFAULT '[]',
        message TEXT DEFAULT '',
        created_at TEXT NOT NULL,
        updated_at TEXT,
        closed_at TEXT
    )""",
    # open=1 açık parti, NULL kapalı: kullanıcı başına (DB başına) tek açık parti
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_apply_batches_open ON apply_batches(open)",
    """CREATE TABLE IF NOT EXISTS apply_batch_items (
        batch_id TEXT NOT NULL,
        job_id TEXT NOT NULL,
        position INTEGER NOT NULL DEFAULT 0,
        title TEXT DEFAULT '',
        company TEXT DEFAULT '',
        apply_url TEXT DEFAULT '',
        site TEXT DEFAULT '',
        state TEXT NOT NULL DEFAULT 'queued',
        reason TEXT DEFAULT '',
        token TEXT DEFAULT '',
        updated_at TEXT,
        PRIMARY KEY (batch_id, job_id)
    )""",
    "CREATE INDEX IF NOT EXISTS idx_apply_batch_items_job ON apply_batch_items(job_id)",
]
_ADDED_COLS: dict[str, dict[str, str]] = {  # sonradan eklenen sütunlar: tablo -> {sütun: tanım}
    "apply_batches": {"message": "TEXT DEFAULT ''", "closed_at": "TEXT"},
    "apply_batch_items": {"site": "TEXT DEFAULT ''", "token": "TEXT DEFAULT ''"},
}
_inited: set[str] = set()


def init() -> None:
    path = platform_db.default_db_path()
    if path in _inited:
        return
    with connect() as c:
        for sql in CREATE_SQL:
            c.execute(sql)
        for table, cols in _ADDED_COLS.items():
            have = {r[1] for r in c.execute(f"PRAGMA table_info({table})")}
            for col, ddl in cols.items():
                if col not in have:
                    c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")
    _inited.add(path)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# --- Öneri süzgeci -----------------------------------------------------------------------------

def _host(url: str) -> str:
    try:
        return (urlparse(url or "").hostname or "").lower()
    except ValueError:
        return ""


def _on_host(host: str, domain: str) -> bool:
    return host == domain or host.endswith("." + domain)


def _val(x) -> str:
    return getattr(x, "value", x) or ""


def target_url(job) -> str:
    """Formun açılacağı adres; yoksa ''."""
    for u in (job.apply_url, job.url if _val(job.apply_type) == "easy_apply" else ""):
        if (u or "").startswith(("http://", "https://")):
            return u
    return ""


def site_of(job) -> str:
    return _host(target_url(job)).removeprefix("www.") or job.source


def job_skip_reason(job) -> str | None:
    """Tek ilan için atlama nedeni (aynı-parti firma denetimi hariç); uygunsa None."""
    if _val(job.status) == "applied" or pk.already_applied_job(job.id, job):
        return R_APPLIED
    if pk.company_history(job.company, exclude_ref=pk.job_ref(job.id)):
        return R_COMPANY
    if _val(job.apply_type) == "email":
        return R_EMAIL
    url = target_url(job)
    host = _host(url)
    if job.source == "linkedin" or _on_host(host, "linkedin.com"):
        if _val(job.apply_type) != "easy_apply" and (not host or _on_host(host, "linkedin.com")):
            return R_LINKEDIN
    if not url:
        return R_NO_URL
    if any(_on_host(host, d) for d in LOGIN_HOSTS):
        return R_LOGIN
    return None


def _score(job) -> int:
    try:
        return int((job.ai_eval or {}).get("score") or 0)
    except (TypeError, ValueError):
        return 0


def _reason_text(job) -> str:
    ev = job.ai_eval or {}
    r = ev.get("reason") or ((ev.get("reasons") or [""])[0] if isinstance(ev.get("reasons"), list) else "")
    return str(r or "")[:300]


async def suggested(store=None) -> dict:
    """Kararı apply, açık, adresi olan, aynı firmaya başvurulmamış ilanlar; puan azalan, en çok 20."""
    store = store or pk.job_store()
    jobs, _ = await store.list(decision="apply", sort="fit", limit=1000)
    jobs = [j for j in jobs if _val(j.status) not in ("skipped", "applied", "interview", "rejected")]
    jobs.sort(key=lambda j: -_score(j))
    items, skipped, seen_company = [], [], set()
    for j in jobs:
        reason = job_skip_reason(j)
        key = pk.normalize_company(j.company)
        if reason is None and key and key in seen_company:
            reason = R_SAME_BATCH
        if reason:
            skipped.append({"job_id": j.id, "reason": reason})
            continue
        if len(items) >= MAX_SUGGESTED:
            continue
        if key:
            seen_company.add(key)
        items.append({"job_id": j.id, "title": j.title, "company": j.company, "score": _score(j),
                      "reason": _reason_text(j), "apply_url": target_url(j), "site": site_of(j)})
    return {"items": items, "skipped": skipped}


# --- Okuma -------------------------------------------------------------------------------------

def _batch_row(batch_id: str):
    with connect() as c:
        return c.execute("SELECT * FROM apply_batches WHERE id=?", (batch_id,)).fetchone()


def _open_row():
    with connect() as c:
        return c.execute("SELECT * FROM apply_batches WHERE open=1").fetchone()


def _items(batch_id: str) -> list[dict]:
    with connect() as c:
        rows = c.execute("SELECT * FROM apply_batch_items WHERE batch_id=? ORDER BY position",
                         (batch_id,)).fetchall()
    return [dict(r) for r in rows]


def _item(batch_id: str, job_id: str) -> dict | None:
    with connect() as c:
        r = c.execute("SELECT * FROM apply_batch_items WHERE batch_id=? AND job_id=?",
                      (batch_id, job_id)).fetchone()
    return dict(r) if r else None


def effective_auto_submit(row) -> bool:
    """Onay anındaki tercih VE şu anki ayar: kullanıcı ayarı kapatırsa süren parti de gönderemez."""
    from app.platform.settings import get_setting

    return bool(row["auto_submit"]) and get_setting("batch_auto_submit", False) is True


def _view(row) -> dict:
    items = []
    for it in _items(row["id"]):
        p = pk.get_packet_for_job(it["job_id"])
        items.append({"job_id": it["job_id"], "title": it["title"], "company": it["company"],
                      "apply_url": it["apply_url"], "site": it["site"], "state": it["state"],
                      "reason": it["reason"] or "", "packet_status": p["status"] if p else None,
                      "updated_at": it["updated_at"]})
    return {"id": row["id"], "created_at": row["created_at"], "status": row["status"],
            "auto_submit": effective_auto_submit(row), "message": row["message"] or "",
            "expires_at": _expires(row["created_at"]), "items": items}


def _expires(created_at: str) -> str:
    return (datetime.fromisoformat(created_at) + APPROVAL_TTL).isoformat()


def get_batch(batch_id: str) -> dict | None:
    init()
    row = _batch_row(batch_id)
    return _view(row) if row else None


def current() -> dict | None:
    """Açık parti; yoksa en son parti (bittiğini/iptalini görmek için); hiç yoksa None."""
    init()
    row = _open_row()
    if row is None:
        with connect() as c:
            row = c.execute("SELECT * FROM apply_batches ORDER BY created_at DESC LIMIT 1").fetchone()
    return _view(row) if row else None


# --- Yazma -------------------------------------------------------------------------------------

def _set_state(c, batch_id: str, job_id: str, state: str, reason: str | None, *, check: bool = True) -> None:
    """Geçişi tablodan denetleyip yazar; geçersizse BatchError(400)."""
    r = c.execute("SELECT state FROM apply_batch_items WHERE batch_id=? AND job_id=?",
                  (batch_id, job_id)).fetchone()
    if r is None:
        raise BatchError(404, "İlan bu partide değil.")
    if state not in ITEM_STATES:
        raise BatchError(400, f"Bilinmeyen durum: {state}")
    if r["state"] == state:
        if reason is not None:
            c.execute("UPDATE apply_batch_items SET reason=?, updated_at=? WHERE batch_id=? AND job_id=?",
                      (reason[:200], _now(), batch_id, job_id))
        return
    if check and state not in TRANSITIONS[r["state"]]:
        raise BatchError(400, f"Geçersiz geçiş: {r['state']} -> {state}")
    # öğe bitince (submitted/skipped/failed, iptal dahil) tek kullanımlık token geçersiz
    c.execute("UPDATE apply_batch_items SET state=?, reason=?, updated_at=?, "
              "token=CASE WHEN ? THEN '' ELSE token END WHERE batch_id=? AND job_id=?",
              (state, (reason or "")[:200], _now(), int(state in TERMINAL), batch_id, job_id))


def _refresh_status(c, batch_id: str) -> None:
    """Açık partinin bütün öğeleri bittiyse parti `done` olur."""
    b = c.execute("SELECT status FROM apply_batches WHERE id=?", (batch_id,)).fetchone()
    if b is None or b["status"] not in BATCH_OPEN:
        return
    left = c.execute("SELECT COUNT(*) FROM apply_batch_items WHERE batch_id=? AND state NOT IN (?,?,?)",
                     (batch_id, *sorted(TERMINAL))).fetchone()[0]
    if left == 0:
        now = _now()
        c.execute("UPDATE apply_batches SET status='done', open=NULL, updated_at=?, closed_at=? WHERE id=?",
                  (now, now, batch_id))


FREES_SLOT = frozenset({"submitted", "skipped", "failed", "needs_user"})


def transition(batch_id: str, job_id: str, state: str, reason: str | None = None) -> None:
    with connect() as c:
        _set_state(c, batch_id, job_id, state, reason)
        _refresh_status(c, batch_id)
    if state in FREES_SLOT:
        _kick(batch_id)


def insert_batch(items: list[dict], auto_submit: bool) -> dict:
    """Onay kaydını yazar. items: [{job_id, title, company, apply_url, site, state, reason}].
    Açık parti varsa BatchError(409)."""
    import sqlite3

    init()
    bid = uuid.uuid4().hex[:12]
    now = _now()
    from app.platform import tenancy

    who = tenancy.current_user_id()
    try:
        with connect() as c:
            c.execute("INSERT INTO apply_batches (id, status, open, auto_submit, approved_by, approved_job_ids, "
                      "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
                      (bid, "running", 1, int(bool(auto_submit)), "" if who is None else str(who),
                       json.dumps([i["job_id"] for i in items]), now, now))
            for n, it in enumerate(items):
                c.execute("INSERT INTO apply_batch_items (batch_id, job_id, position, title, company, apply_url, "
                          "site, state, reason, updated_at, token) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                          (bid, it["job_id"], n, it.get("title", ""), it.get("company", ""),
                           it.get("apply_url", ""), it.get("site", ""), it.get("state", "queued"),
                           it.get("reason", ""), now,
                           "" if it.get("state", "queued") in TERMINAL else secrets.token_urlsafe(16)))
            _refresh_status(c, bid)
    except sqlite3.IntegrityError:
        raise BatchError(409, "Süren bir toplu başvuru var. Önce onu bitir ya da iptal et.") from None
    return get_batch(bid)


async def create_batch(job_ids: list[str], store=None) -> dict:
    """Kullanıcının toplu onayı. Uygun olmayan ilanlar `skipped` (nedenli) yazılır."""
    from app.platform.settings import get_setting

    init()
    if _open_row() is not None:
        raise BatchError(409, "Süren bir toplu başvuru var. Önce onu bitir ya da iptal et.")
    ids = list(dict.fromkeys(j for j in job_ids if j))
    if not ids:
        raise BatchError(400, "İlan seçilmedi.")
    if len(ids) > MAX_SUGGESTED:
        raise BatchError(400, f"Bir partide en çok {MAX_SUGGESTED} ilan olabilir.")
    store = store or pk.job_store()
    items, seen = [], set()
    for jid in ids:
        job = await store.get(jid)
        if job is None:
            items.append({"job_id": jid, "state": "skipped", "reason": R_NOT_FOUND})
            continue
        reason = job_skip_reason(job)
        if reason is None and (job.ai_eval or {}).get("decision") != "apply":
            reason = R_NOT_SUGGESTED
        if reason is None and _val(job.status) in ("skipped", "interview", "rejected"):
            reason = R_NOT_SUGGESTED
        key = pk.normalize_company(job.company)
        if reason is None and key and key in seen:
            reason = R_SAME_BATCH
        if reason is None and key:
            seen.add(key)
        items.append({"job_id": jid, "title": job.title, "company": job.company, "apply_url": target_url(job),
                      "site": site_of(job), "state": "skipped" if reason else "queued", "reason": reason or ""})
    if not any(i["state"] == "queued" for i in items):
        raise BatchError(400, "Başvurulacak uygun ilan yok.")
    batch = insert_batch(items, get_setting("batch_auto_submit", False) is True)
    start_runner(batch["id"])
    return get_batch(batch["id"])


def set_item_state(batch_id: str, job_id: str, state: str, reason: str | None = None) -> dict:
    """Telefonun bildirdiği geçiş."""
    init()
    row = _batch_row(batch_id)
    if row is None:
        raise BatchError(404, "Parti bulunamadı.")
    if row["status"] not in BATCH_OPEN:
        raise BatchError(409, "Parti kapalı.")
    if state == "submitted":
        raise BatchError(400, "Gönderim /api/applications/observed ile bildirilir.")
    if state not in PHONE_STATES:
        raise BatchError(400, f"Geçersiz durum: {state}")
    transition(batch_id, job_id, state, reason)
    return get_batch(batch_id)


def cancel(batch_id: str) -> dict:
    init()
    row = _batch_row(batch_id)
    if row is None:
        raise BatchError(404, "Parti bulunamadı.")
    if row["status"] not in BATCH_OPEN:
        raise BatchError(409, "Parti zaten kapalı.")
    _stop_generation(batch_id)
    now = _now()
    with connect() as c:
        for it in c.execute("SELECT job_id, state FROM apply_batch_items WHERE batch_id=?", (batch_id,)).fetchall():
            if it["state"] not in TERMINAL:
                _set_state(c, batch_id, it["job_id"], "skipped", R_CANCELLED)
        c.execute("UPDATE apply_batches SET status='cancelled', open=NULL, updated_at=?, closed_at=? WHERE id=?",
                  (now, now, batch_id))
    return get_batch(batch_id)


def mark_submitted(job_id: str) -> bool:
    """applications/observed kancası: açık partideki ilanı `submitted` yapar."""
    init()
    row = _open_row()
    if row is None:
        return False
    it = _item(row["id"], job_id)
    if it is None or it["state"] in TERMINAL:
        return False
    transition(row["id"], job_id, "submitted", "")
    return True


def fill_batch_info(job_id: str) -> dict | None:
    """fill-context için: ilan açık partide, bitmemiş ve onay 24 saati geçmemişse onay bilgisi."""
    init()
    row = _open_row()
    if row is None:
        return None
    it = _item(row["id"], job_id)
    if it is None or it["state"] in TERMINAL or not it.get("token"):
        return None
    expires = _expires(row["created_at"])
    if datetime.now(timezone.utc) >= datetime.fromisoformat(expires):
        return None
    return {"id": row["id"], "approved_at": row["created_at"], "auto_submit": effective_auto_submit(row),
            "expires_at": expires, "token": it["token"] or None}


# --- Paket üretimi (ileri bakış 1: en çok MAX_PARALLEL öğe pencerede) ---------------------------------------------

_runners: dict[str, asyncio.Task] = {}      # kullanıcı anahtarı (DB yolu) -> koşucu görev
_packet_ids: dict[str, set[str]] = {}       # kullanıcı anahtarı -> bu partinin başlattığı paketler


def _key() -> str:
    return platform_db.default_db_path()


def runner_alive() -> bool:
    t = _runners.get(_key())
    return bool(t and not t.done())


def start_runner(batch_id: str) -> None:
    if runner_alive():
        return
    _runners[_key()] = asyncio.create_task(run_generation(batch_id))


def _limit_message(exc) -> str:
    try:
        return exc.message("devam edebilir") + " Kalan ilanlar bekliyor."
    except Exception:  # noqa: BLE001
        return "Yapay zeka kullanım sınırı doldu. Kalan ilanlar bekliyor."


ACTIVE = frozenset({"preparing", "ready", "filling"})  # ileri bakış penceresinde yer tutan durumlar
_wakes: dict[str, asyncio.Event] = {}       # kullanıcı anahtarı -> koşucuyu uyandıran olay


def _kick(batch_id: str) -> None:
    """Öğe bitti ya da needs_user oldu: pencere boşaldı, sıradakinin paketi başlasın (ileri bakış 1)."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return  # döngü dışı (eşzamanlı test/betik): koşucu yok
    if runner_alive():
        ev = _wakes.get(_key())
        if ev is not None:
            ev.set()
        return
    row = _batch_row(batch_id)
    if row is None or row["status"] != "running":
        return
    if any(i["state"] == "queued" for i in _items(batch_id)):
        start_runner(batch_id)


async def run_generation(batch_id: str) -> None:
    """Tembel paket üretimi (WORKER_RULES "Toplu başvuruda Claude kullanımı"): yalnız sıradaki ilan ve
    ondan sonraki bir ilan hazırlanır. Pencere = preparing/ready/filling öğe sayısı, en çok MAX_PARALLEL.
    Öğe submitted/skipped/needs_user/failed olunca `_kick` koşucuyu uyandırır ya da yeniden başlatır.
    Partide paket ön yazısız üretilir (zorunlu ön yazı alanında "Ön yazı yaz" ile ayrıca)."""
    from app.ai.providers.base import ProviderLimited

    init()
    key = _key()
    started = _packet_ids.setdefault(key, set())
    wake = _wakes[key] = asyncio.Event()
    limited: list = []

    def still_open() -> bool:
        r = _batch_row(batch_id)
        return bool(r and r["status"] == "running")

    def tr(job_id: str, state: str, reason: str) -> None:
        """Koşucu geçişi; bu arada telefon/observed öğeyi ilerlettiyse (ör. submitted) sessizce geçer."""
        try:
            transition(batch_id, job_id, state, reason)
        except BatchError:
            pass

    async def one(job_id: str) -> None:
        try:
            p = await pk.start_packet(job_id, include_cover_letter=False)
        except ProviderLimited as exc:
            limited.append(exc)
            tr(job_id, "waiting_ai", _limit_message(exc))
            return
        except pk.AlreadyApplied:
            tr(job_id, "skipped", R_APPLIED)
            return
        except LookupError:
            tr(job_id, "skipped", R_NOT_FOUND)
            return
        except Exception as exc:  # noqa: BLE001
            log.exception("Toplu paket başlatılamadı")
            tr(job_id, "failed", str(exc)[:200] or "Paket üretilemedi")
            return
        pid = p["id"]
        started.add(pid)
        try:
            if p["status"] not in ("ready", "failed"):
                p = await pk.wait_packet(pid)
        except Exception as exc:  # noqa: BLE001  (zaman aşımı vb.)
            tr(job_id, "failed", str(exc)[:200] or "Paket üretilemedi")
            return
        finally:
            started.discard(pid)
        if p and p["status"] == "ready":
            tr(job_id, "ready", "")
        else:
            tr(job_id, "failed", ((p or {}).get("error") or "Paket üretilemedi")[:200])

    pending: set[asyncio.Task] = set()
    try:
        while True:
            wake.clear()
            if not limited and still_open():
                items = _items(batch_id)
                active = sum(i["state"] in ACTIVE for i in items)
                for i in items:
                    if active >= MAX_PARALLEL:
                        break
                    if i["state"] not in ("queued", "waiting_ai"):
                        continue
                    tr(i["job_id"], "preparing", "")
                    pending.add(asyncio.create_task(one(i["job_id"])))
                    active += 1
            if not pending:
                break  # pencere dolu ya da kuyruk boş: _kick yeniden başlatır
            w = asyncio.create_task(wake.wait())
            done, _ = await asyncio.wait({*pending, w}, return_when=asyncio.FIRST_COMPLETED)
            w.cancel()
            pending -= done
    finally:
        for t in pending:
            t.cancel()
        if _wakes.get(key) is wake:
            _wakes.pop(key, None)
    def _finish() -> None:
        with connect() as c:
            if limited:
                msg = _limit_message(limited[0])
                for i in c.execute("SELECT job_id FROM apply_batch_items WHERE batch_id=? AND state='queued'",
                                   (batch_id,)).fetchall():
                    _set_state(c, batch_id, i["job_id"], "waiting_ai", msg)
                c.execute("UPDATE apply_batches SET message=?, updated_at=? WHERE id=?", (msg, _now(), batch_id))
            else:
                c.execute("UPDATE apply_batches SET message='', updated_at=? WHERE id=? AND status='running'",
                          (_now(), batch_id))
            _refresh_status(c, batch_id)

    await asyncio.to_thread(_finish)


def resume_if_possible() -> None:
    """GET current kancası: sınır kalktıysa waiting_ai öğelerini yeniden kuyruğa alır."""
    row = _open_row()
    if row is None or row["status"] != "running" or runner_alive():
        return
    if not any(i["state"] == "waiting_ai" for i in _items(row["id"])):
        return
    try:
        from app.ai.providers.registry import get_registry

        if get_registry().limit_for_task("cv"):
            return
    except Exception:  # noqa: BLE001
        return
    start_runner(row["id"])


def _stop_generation(batch_id: str) -> bool:
    """Koşucuyu ve başlattığı paket üretimlerini keser; `preparing` öğeleri kuyruğa döner."""
    key = _key()
    stopped = False
    t = _runners.pop(key, None)
    if t and not t.done():
        t.cancel()
        stopped = True
    for pid in list(_packet_ids.pop(key, set())):
        pt = pk._tasks.get(pid)
        if pt and not pt.done():
            pt.cancel()
            stopped = True
        try:
            pk._update(pid, status="failed", error=R_STOPPED)
        except Exception:  # noqa: BLE001
            log.exception("Paket durumu yazılamadı")
    with connect() as c:
        for i in c.execute("SELECT job_id FROM apply_batch_items WHERE batch_id=? AND state='preparing'",
                           (batch_id,)).fetchall():
            _set_state(c, batch_id, i["job_id"], "queued", R_STOPPED)
    return stopped


def stop_user() -> bool:
    """POST /api/ai/stop kancası: açık partinin paket üretimini keser, partiyi `paused` yapar."""
    init()
    row = _open_row()
    if row is None:
        return False
    stopped = _stop_generation(row["id"])
    if row["status"] == "running":
        with connect() as c:
            c.execute("UPDATE apply_batches SET status='paused', message=?, updated_at=? WHERE id=?",
                      ("Paket üretimi durduruldu.", _now(), row["id"]))
    return stopped
