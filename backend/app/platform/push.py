"""Web Push: VAPID anahtarları SecretStore'da, abonelikler SQLite'ta."""

from __future__ import annotations

import base64
import json
import logging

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


def send_push(title: str, body: str, url: str = "/") -> int:
    """Tüm abonelere bildirim yollar; gönderilen sayıyı döner. Hata fırlatmaz."""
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
