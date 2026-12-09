"""Arama Profili: her yapay zeka işine eklenen kalıcı, düz yazı prompt.

Veritabanında yoksa `<DATA_DIR>/profile/arama_profili.md` dosyasından bir kez
tohumlanır; dosya da yoksa boş başlar.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from app.platform.db import connect, default_data_dir

CREATE_SQL = """CREATE TABLE IF NOT EXISTS search_profile (
    id INTEGER PRIMARY KEY CHECK (id = 1), text TEXT NOT NULL, updated_at TEXT NOT NULL)"""
MAX_LEN = 50_000


def seed_path() -> Path:
    return default_data_dir() / "profile" / "arama_profili.md"


def init(db_path: str | None = None, seed: Path | None = None) -> None:
    with connect(db_path) as c:
        c.execute(CREATE_SQL)
        if c.execute("SELECT 1 FROM search_profile WHERE id=1").fetchone():
            return
        path = seed or seed_path()
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        c.execute("INSERT INTO search_profile (id, text, updated_at) VALUES (1, ?, ?)",
                  (text, datetime.now(timezone.utc).isoformat()))


def get_profile(db_path: str | None = None) -> dict:
    init(db_path)
    with connect(db_path) as c:
        r = c.execute("SELECT text, updated_at FROM search_profile WHERE id=1").fetchone()
    return {"text": r["text"], "updated_at": r["updated_at"]}


def set_profile(text: str, db_path: str | None = None) -> dict:
    if len(text) > MAX_LEN:
        raise ValueError(f"Arama Profili en fazla {MAX_LEN} karakter olabilir")
    init(db_path)
    with connect(db_path) as c:
        c.execute("UPDATE search_profile SET text=?, updated_at=? WHERE id=1",
                  (text, datetime.now(timezone.utc).isoformat()))
    if db_path is None:
        try:
            from app.jobs.search_plan import mark_stale

            mark_stale()
        except Exception:  # noqa: BLE001  plan işareti profil kaydını bozmasın
            pass
    return get_profile(db_path)
