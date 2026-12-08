"""LinkedIn Easy Apply onayları: mod ayarı, günlük sayaç, aralık, 120 sn tek kullanımlık onay.

Sınırlar kodla uygulanır; ayar bunları gevşetemez (üst/alt sınır sıkıştırılır).
"""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone

from app.platform.db import connect
from app.platform.settings import get_setting

DAILY_DEFAULT, DAILY_MAX = 10, 25
INTERVAL_DEFAULT, INTERVAL_MIN = 180, 60
APPROVAL_TTL_SEC = 120

CREATE_SQL = """
CREATE TABLE IF NOT EXISTS easy_apply_approvals (
    id TEXT PRIMARY KEY,
    job_id TEXT DEFAULT '',
    url TEXT DEFAULT '',
    company TEXT DEFAULT '',
    title TEXT DEFAULT '',
    snapshot_hash TEXT NOT NULL,
    day TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    used_at TEXT,
    ok INTEGER,
    reason TEXT DEFAULT ''
);
"""


class EasyApplyError(Exception):
    def __init__(self, status: int, detail: str, retry_after: int | None = None):
        super().__init__(detail)
        self.status, self.detail, self.retry_after = status, detail, retry_after


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _today() -> str:
    return datetime.now().astimezone().date().isoformat()


def _int(v, default: int) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def clamp_daily(v) -> int:
    return max(0, min(DAILY_MAX, _int(v, DAILY_DEFAULT)))


def clamp_interval(v) -> int:
    return max(INTERVAL_MIN, _int(v, INTERVAL_DEFAULT))


def enabled() -> bool:
    return get_setting("easy_apply_enabled", False) is True


def daily_limit() -> int:
    return clamp_daily(get_setting("easy_apply_daily_limit", DAILY_DEFAULT))


def min_interval() -> int:
    return clamp_interval(get_setting("easy_apply_min_interval_sec", INTERVAL_DEFAULT))


def _init(c) -> None:
    c.execute(CREATE_SQL)


def used_today() -> int:
    with connect() as c:
        _init(c)
        return c.execute("SELECT COUNT(*) FROM easy_apply_approvals WHERE day=?", (_today(),)).fetchone()[0]


def status() -> dict:
    return {"enabled": enabled(), "remaining_today": max(0, daily_limit() - used_today()),
            "min_interval_sec": min_interval()}


def _seconds_to_midnight() -> int:
    n = datetime.now().astimezone()
    nxt = (n + timedelta(days=1)).replace(hour=0, minute=0, second=1, microsecond=0)
    return max(1, int((nxt - n).total_seconds()))


def create_approval(job_id: str, url: str, company: str, title: str, snapshot_hash: str,
                    *, already_applied: bool, company_applied: bool) -> dict:
    """Sırayla: mod kapalı 403, daha önce başvuru 409, günlük sınır/aralık 429. Sayaç burada düşer."""
    if not enabled():
        raise EasyApplyError(403, "Easy Apply modu kapalı. Ayarlardan açabilirsin.")
    if already_applied:
        raise EasyApplyError(409, "Bu ilana zaten başvuruldu.")
    if company_applied:
        raise EasyApplyError(409, f"{company or 'Bu firma'} şirketine daha önce başvurulmuş.")
    now = _now()
    with connect() as c:
        _init(c)
        if c.execute("SELECT COUNT(*) FROM easy_apply_approvals WHERE day=?", (_today(),)).fetchone()[0] >= daily_limit():
            raise EasyApplyError(429, "Günlük Easy Apply sınırına ulaşıldı.", _seconds_to_midnight())
        last = c.execute("SELECT created_at FROM easy_apply_approvals ORDER BY created_at DESC LIMIT 1").fetchone()
        if last:
            wait = min_interval() - (now - datetime.fromisoformat(last["created_at"])).total_seconds()
            if wait > 0:
                raise EasyApplyError(429, "Başvurular arasında bekleme süresi dolmadı.", int(wait) + 1)
        aid = secrets.token_urlsafe(12)
        exp = now + timedelta(seconds=APPROVAL_TTL_SEC)
        c.execute("INSERT INTO easy_apply_approvals (id, job_id, url, company, title, snapshot_hash, day, "
                  "created_at, expires_at) VALUES (?,?,?,?,?,?,?,?,?)",
                  (aid, job_id, url, company, title, snapshot_hash, _today(), now.isoformat(), exp.isoformat()))
    return {"approval_id": aid, "expires_at": exp.isoformat()}


def consume_approval(approval_id: str, snapshot_hash: str, ok: bool, reason: str) -> dict:
    """Tek kullanımlık sonuç. Bulunamayan 404, kullanılmış/süresi geçmiş/hash farklı 409."""
    with connect() as c:
        _init(c)
        r = c.execute("SELECT * FROM easy_apply_approvals WHERE id=?", (approval_id,)).fetchone()
        if r is None:
            raise EasyApplyError(404, "Onay bulunamadı.")
        if r["used_at"]:
            raise EasyApplyError(409, "Bu onay zaten kullanıldı.")
        if r["snapshot_hash"] != snapshot_hash:
            raise EasyApplyError(409, "Sayfa içeriği onaydan sonra değişti (hash uyuşmuyor).")
        c.execute("UPDATE easy_apply_approvals SET used_at=?, ok=?, reason=? WHERE id=?",
                  (_now().isoformat(), int(bool(ok)), reason or "", approval_id))
        return dict(r)
