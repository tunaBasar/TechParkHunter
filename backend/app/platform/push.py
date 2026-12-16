"""Web Push: VAPID anahtarları SecretStore'da, abonelikler SQLite'ta."""

from __future__ import annotations

import base64
import json
import logging
import uuid
from datetime import datetime, timezone

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from app.platform.db import connect
from app.platform.secrets import get_secret_store

log = logging.getLogger(__name__)
VAPID_PRIVATE = "vapid_private_pem"
VAPID_PUBLIC = "vapid_public_key"


def init() -> None:
    with connect() as c:
        c.execute("CREATE TABLE IF NOT EXISTS push_subs (endpoint TEXT PRIMARY KEY, sub_json TEXT NOT NULL)")
        c.execute("CREATE TABLE IF NOT EXISTS push_devices (token TEXT PRIMARY KEY, platform TEXT NOT NULL, "
                  "app_version TEXT DEFAULT '', created_at TEXT, last_seen TEXT)")
        c.execute("CREATE TABLE IF NOT EXISTS notifications (id TEXT PRIMARY KEY, title TEXT NOT NULL, "
                  "body TEXT DEFAULT '', url TEXT DEFAULT '/', created_at TEXT NOT NULL, read_at TEXT)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_notif_created ON notifications(created_at)")


def ensure_vapid_keys(store=None) -> str:
    store = store or get_secret_store()
    pub = store.get(VAPID_PUBLIC)
    if pub and store.get(VAPID_PRIVATE):
        return pub
    key = ec.generate_private_key(ec.SECP256R1())
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption()).decode()
    raw = key.public_key().public_bytes(serialization.Encoding.X962,
                                        serialization.PublicFormat.UncompressedPoint)
    pub = base64.urlsafe_b64encode(raw).rstrip(b"=").decode()
    store.set(VAPID_PRIVATE, pem)
    store.set(VAPID_PUBLIC, pub)
    return pub


def save_subscription(sub: dict) -> None:
    init()
    with connect() as c:
        c.execute("INSERT INTO push_subs VALUES (?,?) ON CONFLICT(endpoint) DO UPDATE SET sub_json=excluded.sub_json",
                  (sub["endpoint"], json.dumps(sub)))


def _webpush(**kw):  # test için değiştirilebilir
    from pywebpush import webpush
    return webpush(**kw)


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


def _send_web(title: str, body: str, url: str) -> int:
    init()
    store = get_secret_store()
    try:
        ensure_vapid_keys(store)
    except Exception:
        log.exception("VAPID anahtarı hazırlanamadı")
        return 0
    pem = store.get(VAPID_PRIVATE)
    with connect() as c:
        subs = [json.loads(r["sub_json"]) for r in c.execute("SELECT sub_json FROM push_subs")]
    sent = 0
    for sub in subs:
        try:
            _webpush(subscription_info=sub, data=json.dumps({"title": title, "body": body, "url": url}),
                     vapid_private_key=pem, vapid_claims={"sub": "mailto:admin@localhost"})
            sent += 1
        except Exception as e:
            status = getattr(getattr(e, "response", None), "status_code", None)
            if status in (404, 410):
                with connect() as c:
                    c.execute("DELETE FROM push_subs WHERE endpoint=?", (sub["endpoint"],))
            log.warning("Push gönderilemedi (%s)", status)
    return sent


def send_push(title: str, body: str, url: str = "/") -> int:
    """Bildirimi kaydeder ve Web Push ile yollar; gönderilen sayıyı döner. Hata fırlatmaz.
    (FCM/Android kanalı 2026-12-16 kaldırıldı; push_devices tablosu silinmez, kullanılmaz.)"""
    try:
        record_notification(title, body, url)
    except Exception:
        log.exception("Bildirim kaydedilemedi")
    sent = 0
    try:
        sent += _send_web(title, body, url)
    except Exception:
        log.exception("Web Push kanalı hata verdi")
    return sent
