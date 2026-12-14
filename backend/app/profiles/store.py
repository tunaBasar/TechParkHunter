"""Site profil paketleri: kullanıcının tph.db'sinde `site_profiles` (site başına son paket)."""

from __future__ import annotations

import json

from app.platform.db import connect

CREATE_SQL = """CREATE TABLE IF NOT EXISTS site_profiles (
    site TEXT PRIMARY KEY, pack TEXT NOT NULL, created_at TEXT NOT NULL)"""


def init(db_path: str | None = None) -> None:
    with connect(db_path) as c:
        c.execute(CREATE_SQL)


def save(pack: dict) -> None:
    init()
    with connect() as c:
        c.execute("INSERT OR REPLACE INTO site_profiles (site, pack, created_at) VALUES (?,?,?)",
                  (pack["site"], json.dumps(pack, ensure_ascii=False), pack["created_at"]))


def get(site: str) -> dict | None:
    init()
    with connect() as c:
        r = c.execute("SELECT pack FROM site_profiles WHERE site=?", (site,)).fetchone()
    return json.loads(r["pack"]) if r else None


def delete(site: str) -> bool:
    init()
    with connect() as c:
        return c.execute("DELETE FROM site_profiles WHERE site=?", (site,)).rowcount > 0
