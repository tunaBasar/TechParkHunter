"""Telefonun yakaladığı iş uygulaması bildirimleri (ipuçları), kullanıcının DB'sinde.

Yalnız gelen alanlar (paket, uygulama adı, başlık, metin, zaman) saklanır; içerik
loglanmaz. (package, title, text) karmasıyla tekrarsız. 30 günden eski kayıtlar silinir.
`processed_at` boşsa kayıt henüz bir arama çalışmasında Claude'a verilmemiştir.
"""

from __future__ import annotations

import hashlib
import re
from datetime import datetime, timedelta, timezone

from app.platform.db import connect

RETENTION_DAYS = 30
MAX_ITEMS = 50
PACKAGE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)+$")

CREATE_SQL = """
CREATE TABLE IF NOT EXISTS alert_notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    hash TEXT NOT NULL UNIQUE,
    package TEXT NOT NULL,
    app TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    text TEXT NOT NULL DEFAULT '',
    posted_at TEXT,
    received_at TEXT NOT NULL,
    processed_at TEXT
);
"""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def init() -> None:
    with connect() as c:
        c.execute(CREATE_SQL)


def purge(now: datetime | None = None) -> int:
    init()
    cutoff = ((now or _now()) - timedelta(days=RETENTION_DAYS)).isoformat()
    with connect() as c:
        return c.execute("DELETE FROM alert_notifications WHERE received_at < ?", (cutoff,)).rowcount


def item_hash(package: str, title: str, text: str) -> str:
    return hashlib.sha256("\x1f".join((package, title, text)).encode()).hexdigest()


def add_items(items: list[dict]) -> dict:
    """items: doğrulanmış {package, app, title, text, posted_at}. {received, created, duplicates}."""
    purge()
    now = _now().isoformat()
    created = 0
    with connect() as c:
        for it in items:
            cur = c.execute(
                "INSERT OR IGNORE INTO alert_notifications (hash, package, app, title, text, posted_at, received_at) "
                "VALUES (?,?,?,?,?,?,?)",
                (item_hash(it["package"], it["title"], it["text"]), it["package"], it.get("app") or "",
                 it["title"], it["text"], it.get("posted_at"), now))
            created += cur.rowcount
    return {"received": len(items), "created": created, "duplicates": len(items) - created}


def _row(r) -> dict:
    return {k: r[k] for k in ("id", "package", "app", "title", "text", "posted_at", "received_at", "processed_at")}


def list_recent(limit: int = 20) -> list[dict]:
    purge()
    with connect() as c:
        rows = c.execute("SELECT * FROM alert_notifications ORDER BY received_at DESC, id DESC LIMIT ?",
                         (limit,)).fetchall()
    return [_row(r) for r in rows]


def unprocessed(limit: int = MAX_ITEMS) -> list[dict]:
    purge()
    with connect() as c:
        rows = c.execute("SELECT * FROM alert_notifications WHERE processed_at IS NULL ORDER BY id LIMIT ?",
                         (limit,)).fetchall()
    return [_row(r) for r in rows]


def count_unprocessed() -> int:
    init()
    with connect() as c:
        return c.execute("SELECT COUNT(*) FROM alert_notifications WHERE processed_at IS NULL").fetchone()[0]


def mark_processed(ids: list[int]) -> None:
    if not ids:
        return
    now = _now().isoformat()
    with connect() as c:
        c.executemany("UPDATE alert_notifications SET processed_at=? WHERE id=?", [(now, i) for i in ids])
