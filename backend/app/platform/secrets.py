"""Şifreli sır kasası (Fernet). Değerler SQLite'ta şifreli durur.

Ana anahtar: `TPH_MASTER_KEY` ortam değişkeni (Fernet anahtarı ya da herhangi
bir parola; parola ise SHA-256 ile türetilir). Yoksa `data/secret.key`
dosyası 0600 izinle üretilir.
"""

from __future__ import annotations

import base64
import hashlib
import os
from datetime import datetime, timezone
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from app.platform.db import connect, default_data_dir

CREATE_SQL = """
CREATE TABLE IF NOT EXISTS secrets (
    name TEXT PRIMARY KEY,
    value_enc BLOB NOT NULL,
    updated_at TEXT NOT NULL
);
"""


def _normalize_key(raw: str) -> bytes:
    raw = raw.strip()
    try:
        if len(base64.urlsafe_b64decode(raw.encode())) == 32:
            return raw.encode()
    except Exception:
        pass
    return base64.urlsafe_b64encode(hashlib.sha256(raw.encode()).digest())


def load_master_key(key_path: str | Path | None = None) -> bytes:
    env = os.environ.get("TPH_MASTER_KEY", "").strip()
    if env:
        return _normalize_key(env)
    path = Path(key_path) if key_path else default_data_dir() / "secret.key"
    if path.exists():
        return path.read_bytes().strip()
    path.parent.mkdir(parents=True, exist_ok=True)
    key = Fernet.generate_key()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(key)
    os.chmod(path, 0o600)
    return key


class SecretStore:
    def __init__(self, db_path: str | None = None, key_path: str | Path | None = None,
                 master_key: str | bytes | None = None):
        self._db_path = db_path
        if master_key is not None:
            raw = master_key.decode() if isinstance(master_key, bytes) else master_key
            self._key = _normalize_key(raw)
        else:
            self._key = load_master_key(key_path)
        self._fernet = Fernet(self._key)
        self._init()

    def _init(self) -> None:
        with connect(self._db_path) as c:
            c.execute(CREATE_SQL)

    def get(self, name: str) -> str | None:
        with connect(self._db_path) as c:
            row = c.execute("SELECT value_enc FROM secrets WHERE name=?", (name,)).fetchone()
        if not row:
            return None
        try:
            return self._fernet.decrypt(bytes(row["value_enc"])).decode()
        except InvalidToken:
            return None

    def set(self, name: str, value: str) -> None:
        enc = self._fernet.encrypt(value.encode())
        now = datetime.now(timezone.utc).isoformat()
        with connect(self._db_path) as c:
            c.execute(
                "INSERT INTO secrets (name, value_enc, updated_at) VALUES (?,?,?) "
                "ON CONFLICT(name) DO UPDATE SET value_enc=excluded.value_enc, "
                "updated_at=excluded.updated_at",
                (name, enc, now),
            )

    def delete(self, name: str) -> None:
        with connect(self._db_path) as c:
            c.execute("DELETE FROM secrets WHERE name=?", (name,))

    def names(self) -> list[str]:
        with connect(self._db_path) as c:
            return [r["name"] for r in c.execute("SELECT name FROM secrets ORDER BY name")]

    def describe(self) -> list[dict]:
        """Değersiz özet: [{name, set, updated_at}]."""
        with connect(self._db_path) as c:
            rows = c.execute("SELECT name, updated_at FROM secrets ORDER BY name").fetchall()
        return [{"name": r["name"], "set": True, "updated_at": r["updated_at"]} for r in rows]


_store: SecretStore | None = None


def get_secret_store() -> SecretStore:
    global _store
    if _store is None:
        _store = SecretStore()
    return _store


def reset_secret_store() -> None:
    global _store
    _store = None
