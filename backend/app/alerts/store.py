"""İş alarmı kayıtları (`alerts` tablosu) ve sitede kurulum tasarımı.

Durumlar: proposed -> approved -> active, ya da proposed -> rejected.
Alarmı sitede kurmak yalnızca kullanıcı onayından sonra ve
`settings.ALERTS_LIVE_SETUP` bayrağı açıkken yapılır.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

import aiosqlite

STATUSES = ("proposed", "approved", "active", "rejected")

CREATE_SQL = """
CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    site TEXT NOT NULL,
    query TEXT NOT NULL,
    location TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'proposed',
    reason TEXT NOT NULL DEFAULT '',
    last_error TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(site, query, location)
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class AlertStore:
    def __init__(self, db_path: str):
        self.db_path = db_path

    async def init(self) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(CREATE_SQL)
            await db.commit()

    async def propose(self, site: str, query: str, location: str = "", reason: str = "") -> Optional[int]:
        """Yeni öneri ekler; aynı (site, sorgu, konum) varsa None döner."""
        now = _now()
        async with aiosqlite.connect(self.db_path, timeout=15, isolation_level=None) as db:
            try:
                cur = await db.execute(
                    "INSERT INTO alerts (site, query, location, status, reason, created_at, updated_at) "
                    "VALUES (?, ?, ?, 'proposed', ?, ?, ?)",
                    (site, query.strip(), location.strip(), reason, now, now))
            except aiosqlite.IntegrityError:
                return None
            await db.commit()
            return cur.lastrowid

    async def list(self, status: Optional[str] = None) -> list[dict]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            sql, args = "SELECT * FROM alerts", []
            if status:
                sql += " WHERE status = ?"
                args.append(status)
            cur = await db.execute(sql + " ORDER BY id DESC", args)
            return [dict(r) for r in await cur.fetchall()]

    async def get(self, alert_id: int) -> Optional[dict]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute("SELECT * FROM alerts WHERE id = ?", (alert_id,))
            row = await cur.fetchone()
            return dict(row) if row else None

    async def set_status(self, alert_id: int, status: str, error: str = "") -> bool:
        if status not in STATUSES:
            raise ValueError(status)
        async with aiosqlite.connect(self.db_path, timeout=15, isolation_level=None) as db:
            cur = await db.execute(
                "UPDATE alerts SET status = ?, last_error = ?, updated_at = ? WHERE id = ?",
                (status, error, _now(), alert_id))
            await db.commit()
            return cur.rowcount > 0
