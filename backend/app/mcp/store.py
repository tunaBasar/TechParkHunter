"""MCP OAuth durumu: istemciler, bekleyen istekler, kodlar, token'lar (SQLite).

Token'lar ve kodlar yalnızca SHA-256 özetiyle saklanır. OAuth kayıtları ortak
shared.db'dedir; her token bir kullanıcıya (user_id) bağlıdır ve araçlar o
kullanıcının bağlamında çalışır. Arama Profili yedekleri kullanıcının DB'sindedir.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import time

from app.platform.db import connect
from app.platform.tenancy import shared_connect

ACCESS_TTL = 3600  # 1 saat
REFRESH_TTL = 30 * 86400  # 30 gün
CODE_TTL = 300
PENDING_TTL = 600
MAX_CLIENTS = 100

CREATE_SQL = [
    "CREATE TABLE IF NOT EXISTS mcp_clients (client_id TEXT PRIMARY KEY, data TEXT NOT NULL,"
    " created_at INTEGER NOT NULL, last_used_at INTEGER)",
    "CREATE TABLE IF NOT EXISTS mcp_pending (id TEXT PRIMARY KEY, data TEXT NOT NULL,"
    " expires_at INTEGER NOT NULL)",
    "CREATE TABLE IF NOT EXISTS mcp_codes (code_hash TEXT PRIMARY KEY, data TEXT NOT NULL,"
    " expires_at INTEGER NOT NULL)",
    "CREATE TABLE IF NOT EXISTS mcp_tokens (token_hash TEXT PRIMARY KEY, kind TEXT NOT NULL,"
    " client_id TEXT NOT NULL, family TEXT NOT NULL, scopes TEXT NOT NULL DEFAULT '',"
    " resource TEXT, created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL, user_id INTEGER)",
    "CREATE INDEX IF NOT EXISTS idx_mcp_tokens_client ON mcp_tokens(client_id)",
]
USER_SQL = ("CREATE TABLE IF NOT EXISTS mcp_profile_backups (id INTEGER PRIMARY KEY AUTOINCREMENT,"
            " text TEXT NOT NULL, backed_up_at TEXT NOT NULL, source TEXT NOT NULL DEFAULT 'mcp')")


def init() -> None:
    from app.platform.tenancy import init_shared

    init_shared()
    with shared_connect() as c:
        for sql in CREATE_SQL:
            c.execute(sql)
        cols = {r["name"] for r in c.execute("PRAGMA table_info(mcp_tokens)")}
        if "user_id" not in cols:
            c.execute("ALTER TABLE mcp_tokens ADD COLUMN user_id INTEGER")


def init_user() -> None:
    with connect() as c:
        c.execute(USER_SQL)


def delete_user(user_id: int) -> None:
    init()
    with shared_connect() as c:
        c.execute("DELETE FROM mcp_tokens WHERE user_id=?", (user_id,))


def now() -> int:
    return int(time.time())


def h(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


# --- istemciler -------------------------------------------------------------

def save_client(client_id: str, data: dict) -> None:
    init()
    with shared_connect() as c:
        c.execute("INSERT OR REPLACE INTO mcp_clients (client_id, data, created_at) VALUES (?,?,?)",
                  (client_id, json.dumps(data), now()))


def get_client(client_id: str) -> dict | None:
    init()
    with shared_connect() as c:
        r = c.execute("SELECT data FROM mcp_clients WHERE client_id=?", (client_id,)).fetchone()
    return json.loads(r["data"]) if r else None


def client_count() -> int:
    init()
    with shared_connect() as c:
        return c.execute("SELECT COUNT(*) FROM mcp_clients").fetchone()[0]


def purge_unused_clients(older_than: int = 3600) -> None:
    """Hiç token almamış, eski kayıtları siler (açık kayıt ucunun şişmesini önler)."""
    init()
    with shared_connect() as c:
        c.execute("DELETE FROM mcp_clients WHERE created_at < ? AND client_id NOT IN "
                  "(SELECT client_id FROM mcp_tokens)", (now() - older_than,))


# --- bekleyen yetkilendirme istekleri ----------------------------------------

def save_pending(data: dict) -> str:
    init()
    pid = secrets.token_urlsafe(24)
    with shared_connect() as c:
        c.execute("DELETE FROM mcp_pending WHERE expires_at < ?", (now(),))
        c.execute("INSERT INTO mcp_pending VALUES (?,?,?)", (pid, json.dumps(data), now() + PENDING_TTL))
    return pid


def get_pending(pid: str) -> dict | None:
    init()
    with shared_connect() as c:
        r = c.execute("SELECT data, expires_at FROM mcp_pending WHERE id=?", (pid,)).fetchone()
    if not r or r["expires_at"] < now():
        return None
    return json.loads(r["data"])


def drop_pending(pid: str) -> None:
    with shared_connect() as c:
        c.execute("DELETE FROM mcp_pending WHERE id=?", (pid,))


# --- yetkilendirme kodları ---------------------------------------------------

def save_code(code: str, data: dict) -> None:
    init()
    with shared_connect() as c:
        c.execute("DELETE FROM mcp_codes WHERE expires_at < ?", (now(),))
        c.execute("INSERT INTO mcp_codes VALUES (?,?,?)", (h(code), json.dumps(data), now() + CODE_TTL))


def get_code(code: str) -> dict | None:
    init()
    with shared_connect() as c:
        r = c.execute("SELECT data, expires_at FROM mcp_codes WHERE code_hash=?", (h(code),)).fetchone()
    if not r or r["expires_at"] < now():
        return None
    return json.loads(r["data"])


def drop_code(code: str) -> None:
    with shared_connect() as c:
        c.execute("DELETE FROM mcp_codes WHERE code_hash=?", (h(code),))


# --- token'lar ---------------------------------------------------------------

def issue_tokens(client_id: str, scopes: list[str], resource: str | None, user_id: int) -> dict:
    init()
    access, refresh = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    family = secrets.token_urlsafe(8)
    t = now()
    sc = " ".join(scopes)
    with shared_connect() as c:
        c.execute("DELETE FROM mcp_tokens WHERE expires_at < ?", (t,))
        ins = ("INSERT INTO mcp_tokens (token_hash, kind, client_id, family, scopes, resource,"
               " created_at, expires_at, user_id) VALUES (?,?,?,?,?,?,?,?,?)")
        c.execute(ins, (h(access), "access", client_id, family, sc, resource, t, t + ACCESS_TTL, user_id))
        c.execute(ins, (h(refresh), "refresh", client_id, family, sc, resource, t, t + REFRESH_TTL, user_id))
    return {"access_token": access, "refresh_token": refresh, "expires_in": ACCESS_TTL, "scope": sc}


def get_token(token: str, kind: str) -> dict | None:
    init()
    with shared_connect() as c:
        r = c.execute("SELECT * FROM mcp_tokens WHERE token_hash=? AND kind=?", (h(token), kind)).fetchone()
        if not r or r["expires_at"] < now():
            return None
        if kind == "access":
            cl = c.execute("SELECT last_used_at FROM mcp_clients WHERE client_id=?",
                           (r["client_id"],)).fetchone()
            if cl and (cl["last_used_at"] or 0) < now() - 60:
                c.execute("UPDATE mcp_clients SET last_used_at=? WHERE client_id=?",
                          (now(), r["client_id"]))
    return dict(r)


def drop_family(family: str) -> None:
    with shared_connect() as c:
        c.execute("DELETE FROM mcp_tokens WHERE family=?", (family,))


def revoke_client(client_id: str, user_id: int) -> bool:
    """Kullanıcının bu istemciye verdiği token'ları siler; istemciyi kullanan başka
    kimse kalmadıysa kaydı da siler. Başkasının istemcisi için False döner."""
    init()
    with shared_connect() as c:
        n = c.execute("DELETE FROM mcp_tokens WHERE client_id=? AND user_id=?", (client_id, user_id)).rowcount
        if n:
            left = c.execute("SELECT 1 FROM mcp_tokens WHERE client_id=? LIMIT 1", (client_id,)).fetchone()
            if not left:
                c.execute("DELETE FROM mcp_clients WHERE client_id=?", (client_id,))
    return bool(n)


def list_connected(user_id: int) -> list[dict]:
    """Kullanıcının geçerli yenileme token'ı olan (bağlı) istemcileri. Sır dönmez."""
    init()
    with shared_connect() as c:
        rows = c.execute(
            "SELECT t.client_id, MIN(t.created_at) AS connected_at, MAX(t.expires_at) AS expires_at,"
            " k.data, k.last_used_at FROM mcp_tokens t JOIN mcp_clients k ON k.client_id=t.client_id"
            " WHERE t.kind='refresh' AND t.expires_at > ? AND t.user_id=? GROUP BY t.client_id",
            (now(), user_id)).fetchall()
    out = []
    for r in rows:
        d = json.loads(r["data"])
        uris = d.get("redirect_uris") or []
        out.append({
            "client_id": r["client_id"],
            "name": d.get("client_name") or "Adsız istemci",
            "redirect": (uris[0] if uris else ""),
            "connected_at": r["connected_at"],
            "last_used_at": r["last_used_at"],
            "expires_at": r["expires_at"],
        })
    return sorted(out, key=lambda x: -(x["connected_at"] or 0))


# --- Arama Profili yedekleri ---------------------------------------------------

def backup_profile(text: str, keep: int = 50) -> None:
    from datetime import datetime, timezone
    init_user()
    with connect() as c:
        c.execute("INSERT INTO mcp_profile_backups (text, backed_up_at) VALUES (?,?)",
                  (text, datetime.now(timezone.utc).isoformat()))
        c.execute("DELETE FROM mcp_profile_backups WHERE id NOT IN "
                  "(SELECT id FROM mcp_profile_backups ORDER BY id DESC LIMIT ?)", (keep,))


def list_profile_backups() -> list[dict]:
    init_user()
    with connect() as c:
        return [dict(r) for r in c.execute(
            "SELECT id, backed_up_at, length(text) AS chars FROM mcp_profile_backups ORDER BY id DESC")]
