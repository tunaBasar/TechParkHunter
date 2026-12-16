"""Uygulama içi bildirim kutusu (SQLite)."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone

from app.platform.db import connect

log = logging.getLogger(__name__)


def init() -> None:
    with connect() as c:
        c.execute("CREATE TABLE IF NOT EXISTS notifications (id TEXT PRIMARY KEY, title TEXT NOT NULL, "
                  "body TEXT DEFAULT '', url TEXT DEFAULT '/', created_at TEXT NOT NULL, read_at TEXT)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_notif_created ON notifications(created_at)")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---- bildirim kutusu ----

def record_notification(title: str, body: str, url: str) -> str:
    init()
    nid = uuid.uuid4().hex
    with connect() as c:
        c.execute("INSERT INTO notifications (id, title, body, url, created_at) VALUES (?,?,?,?,?)",
                  (nid, title, body, url, _now()))
    return nid


def list_notifications(since: str | None = None, limit: int = 50) -> list[dict]:
    init()
    limit = max(1, min(int(limit), 200))
    q, args = "SELECT * FROM notifications", []
    if since:
        q += " WHERE created_at > ?"
        args.append(since)
    q += " ORDER BY created_at DESC LIMIT ?"
    with connect() as c:
        return [dict(r) for r in c.execute(q, args + [limit])]


def mark_read(ids: list[str]) -> int:
    init()
    n = 0
    with connect() as c:
        for i in ids:
            n += c.execute("UPDATE notifications SET read_at=? WHERE id=? AND read_at IS NULL",
                           (_now(), i)).rowcount
    return n


def send_push(title: str, body: str, url: str = "/") -> int:
    """Uygulama içi bildirim kutusuna yazar; yazıldıysa 1 döner. Hata fırlatmaz.
    (Web Push ve FCM yerel masaüstünde 2026-12-16 kaldırıldı; eski push_* tabloları silinmez.)"""
    try:
        record_notification(title, body, url)
        return 1
    except Exception:
        log.exception("Bildirim kaydedilemedi")
        return 0
