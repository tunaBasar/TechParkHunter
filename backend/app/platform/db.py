"""Platform tabloları için küçük SQLite yardımcıları (eşzamanlı, kısa işlemler)."""

from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

_override: str | None = None


def set_db_path(path: str | None) -> None:
    """Testler ve betikler için veritabanı yolunu değiştirir."""
    global _override
    _override = path


def default_db_path() -> str:
    """Bağlamdaki kullanıcının veritabanı (bkz. app/platform/tenancy.py).
    `set_db_path` geçersiz kılması yalnız LEGACY bağlamında (testler/betikler) geçerlidir."""
    from app.config import settings
    from app.platform import tenancy

    if _override and tenancy.current().legacy:
        return _override

    return settings.DATABASE_URL


def default_data_dir() -> Path:
    from app.config import settings

    return Path(settings.DATA_DIR)


_wal_done: set[str] = set()
_wal_lock = threading.Lock()
BUSY_MS = 15000


def open_conn(path: str, timeout: float = 15) -> sqlite3.Connection:
    """Bağlantı açar: busy_timeout + WAL (kalıcıdır, yol başına bir kez denenir). WAL okuyanı
    yazandan, yazanı okuyandan ayırır; eşzamanlı isteklerde "database is locked" azalır."""
    conn = sqlite3.connect(path, timeout=timeout)
    conn.execute(f"PRAGMA busy_timeout={int(timeout * 1000)}")
    if path not in _wal_done and not path.startswith("file:"):
        with _wal_lock:
            try:
                conn.execute("PRAGMA journal_mode=WAL")
                _wal_done.add(path)
            except sqlite3.OperationalError:
                pass  # başka bağlantı kilitli tutuyor: bir sonraki açılışta yeniden denenir
    return conn


@contextmanager
def connect(db_path: str | None = None):
    path = db_path or default_db_path()
    conn = open_conn(path)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()
