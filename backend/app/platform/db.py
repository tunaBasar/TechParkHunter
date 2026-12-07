"""Platform tabloları için küçük SQLite yardımcıları (eşzamanlı, kısa işlemler)."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path

_override: str | None = None


def set_db_path(path: str | None) -> None:
    """Testler ve betikler için veritabanı yolunu değiştirir."""
    global _override
    _override = path


def default_db_path() -> str:
    if _override:
        return _override
    from app.config import settings

    return settings.DATABASE_URL


def default_data_dir() -> Path:
    from app.config import settings

    return Path(settings.DATA_DIR)


@contextmanager
def connect(db_path: str | None = None):
    path = db_path or default_db_path()
    conn = sqlite3.connect(path, timeout=15)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()
