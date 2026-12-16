"""Arama Profili yedekleri (MCP `update_search_profile` öncesi). Kullanıcının DB'sindedir."""

from __future__ import annotations

from datetime import datetime, timezone

from app.platform.db import connect

USER_SQL = ("CREATE TABLE IF NOT EXISTS mcp_profile_backups (id INTEGER PRIMARY KEY AUTOINCREMENT,"
            " text TEXT NOT NULL, backed_up_at TEXT NOT NULL, source TEXT NOT NULL DEFAULT 'mcp')")


def init_user() -> None:
    with connect() as c:
        c.execute(USER_SQL)


def backup_profile(text: str, keep: int = 50) -> None:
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
