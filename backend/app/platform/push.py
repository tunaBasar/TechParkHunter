"""Web Push: VAPID anahtarları SecretStore'da, abonelikler SQLite'ta."""

from __future__ import annotations

import base64
import json
import logging
import time
import uuid
from datetime import datetime, timezone

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from app.platform.db import connect
from app.platform.secrets import get_secret_store, get_shared_secret_store

log = logging.getLogger(__name__)
VAPID_PRIVATE = "vapid_private_pem"
VAPID_PUBLIC = "vapid_public_key"
FCM_SECRET = "fcm_service_account"
FCM_SCOPE = "https://www.googleapis.com/auth/firebase.messaging"
FCM_BAD_CODES = {"UNREGISTERED", "NOT_FOUND"}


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


# ---- mobil cihazlar ----

def save_device(token: str, platform: str, app_version: str = "") -> None:
    import sqlite3

    now = _now()
    for attempt in range(4):  # kilitte 500 yerine kısa yeniden deneme
        try:
            init()
            with connect() as c:
                c.execute("INSERT INTO push_devices (token, platform, app_version, created_at, last_seen) VALUES (?,?,?,?,?) "
                          "ON CONFLICT(token) DO UPDATE SET platform=excluded.platform, app_version=excluded.app_version, "
                          "last_seen=excluded.last_seen", (token, platform, app_version, now, now))
            break
        except sqlite3.OperationalError as e:
            if "locked" not in str(e) or attempt == 3:
                raise
            time.sleep(0.25 * (attempt + 1))
    _release_from_other_users(token)


def _release_from_other_users(token: str) -> None:
    """Aynı telefon başka hesapla oturum açtıysa eski hesabın bildirimleri oraya gitmesin."""
    import sqlite3

    from app.platform import tenancy
    from app.platform.db import open_conn

    me = tenancy.current()
    if me.legacy:
        return
    for uid in tenancy.user_ids():
        if uid == me.id:
            continue
        path = tenancy.user_db_path(uid)
        try:
            c = open_conn(path)
            try:
                c.execute("DELETE FROM push_devices WHERE token=?", (token,))
                c.commit()
            finally:
                c.close()
        except sqlite3.Error:
            pass


def delete_device(token: str) -> None:
    init()
    with connect() as c:
        c.execute("DELETE FROM push_devices WHERE token=?", (token,))


def list_devices() -> list[dict]:
    init()
    with connect() as c:
        return [dict(r) for r in c.execute(
            "SELECT platform, app_version, created_at, last_seen FROM push_devices ORDER BY created_at")]


# ---- FCM hizmet hesabı ----

def validate_service_account(raw) -> dict:
    """JSON metni ya da dict kabul eder; geçersizse ValueError (sır içermeyen mesaj)."""
    try:
        info = json.loads(raw) if isinstance(raw, (str, bytes)) else raw
    except ValueError:
        raise ValueError("Geçerli bir JSON değil.")
    if not isinstance(info, dict):
        raise ValueError("Hizmet hesabı JSON nesnesi olmalı.")
    if info.get("type") != "service_account":
        raise ValueError("type alanı service_account olmalı.")
    for k in ("project_id", "private_key"):
        if not info.get(k) or not isinstance(info[k], str):
            raise ValueError(f"{k} alanı eksik.")
    return info


def _fcm_info(store=None) -> dict | None:
    raw = (store or get_shared_secret_store()).get(FCM_SECRET)
    if not raw:
        return None
    try:
        return validate_service_account(raw)
    except ValueError:
        return None


def fcm_status(store=None) -> dict:
    info = _fcm_info(store)
    return {"fcm_configured": bool(info), "fcm_project_id": info["project_id"] if info else None}


_token_cache: dict = {}


def _fcm_access_token(info: dict) -> str:  # test için değiştirilebilir
    from google.auth.transport.requests import Request
    from google.oauth2 import service_account

    cached = _token_cache.get(info["project_id"])
    if cached and cached[1] - time.time() > 120:
        return cached[0]
    creds = service_account.Credentials.from_service_account_info(info, scopes=[FCM_SCOPE])
    creds.refresh(Request())
    exp = creds.expiry.replace(tzinfo=timezone.utc).timestamp() if creds.expiry else time.time() + 3000
    _token_cache[info["project_id"]] = (creds.token, exp)
    return creds.token


def _http_client():  # test için değiştirilebilir (sahte transport)
    import httpx
    return httpx.Client(timeout=15)


def _fcm_error_code(resp) -> str:
    try:
        err = resp.json().get("error", {})
    except Exception:
        return ""
    for d in err.get("details", []) or []:
        if d.get("errorCode"):
            return d["errorCode"]
    return err.get("status", "")


def _token_invalid_argument(resp) -> bool:
    """INVALID_ARGUMENT yalnızca ayrıntı message.token alanını işaret ediyorsa token hatasıdır."""
    try:
        details = resp.json().get("error", {}).get("details", []) or []
    except Exception:
        return False
    for d in details:
        for v in d.get("fieldViolations", []) or []:
            if v.get("field") == "message.token":
                return True
    return False


def _send_fcm(title: str, body: str, url: str, store) -> int:
    info = _fcm_info(store)
    if not info:
        return 0
    with connect() as c:
        tokens = [r["token"] for r in c.execute("SELECT token FROM push_devices")]
    if not tokens:
        return 0
    access = _fcm_access_token(info)
    endpoint = f"https://fcm.googleapis.com/v1/projects/{info['project_id']}/messages:send"
    sent = 0
    with _http_client() as http:
        for tok in tokens:
            msg = {"message": {"token": tok, "notification": {"title": title, "body": body},
                               "data": {"url": url, "title": title, "body": body},
                               "android": {"priority": "high"}}}
            try:
                r = http.post(endpoint, json=msg, headers={"Authorization": f"Bearer {access}"})
            except Exception as e:
                log.warning("FCM isteği başarısız (%s)", type(e).__name__)
                continue
            if r.status_code < 300:
                sent += 1
                continue
            code = _fcm_error_code(r)
            if code in FCM_BAD_CODES or (code == "INVALID_ARGUMENT" and _token_invalid_argument(r)):
                delete_device(tok)
            log.warning("FCM gönderilemedi (%s %s)", r.status_code, code)
    return sent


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
    """Bildirimi kaydeder, Web Push ve FCM'e yollar; toplam gönderilen sayıyı döner.
    Kanallar birbirinden bağımsızdır; hata fırlatmaz."""
    try:
        record_notification(title, body, url)
    except Exception:
        log.exception("Bildirim kaydedilemedi")
    sent = 0
    try:
        sent += _send_web(title, body, url)
    except Exception:
        log.exception("Web Push kanalı hata verdi")
    try:
        sent += _send_fcm(title, body, url, get_shared_secret_store())
    except Exception as e:
        log.warning("FCM kanalı hata verdi (%s)", type(e).__name__)
    return sent
