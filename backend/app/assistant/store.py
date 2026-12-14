"""Asistan sohbetleri: kullanıcının tph.db'sinde `assistant_threads`, `assistant_messages`."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from app.platform.db import connect

CREATE_SQL = [
    """CREATE TABLE IF NOT EXISTS assistant_threads (
        id TEXT PRIMARY KEY, title TEXT NOT NULL DEFAULT '', job_id TEXT,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS assistant_messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT, thread_id TEXT NOT NULL, role TEXT NOT NULL,
        text TEXT NOT NULL, created_at TEXT NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS idx_am_thread ON assistant_messages(thread_id, id)",
]
TITLE_LEN = 60
LIST_LIMIT = 30


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def init(db_path: str | None = None) -> None:
    with connect(db_path) as c:
        for sql in CREATE_SQL:
            c.execute(sql)


def _msg(r) -> dict:
    return {"id": r["id"], "role": r["role"], "text": r["text"], "created_at": r["created_at"]}


def _thread(r) -> dict:
    return {"id": r["id"], "title": r["title"], "job_id": r["job_id"], "updated_at": r["updated_at"]}


def create_thread(first_text: str, job_id: str | None) -> dict:
    init()
    tid, now = uuid.uuid4().hex, _now()
    title = " ".join(first_text.split())[:TITLE_LEN]
    with connect() as c:
        c.execute("INSERT INTO assistant_threads (id, title, job_id, created_at, updated_at) VALUES (?,?,?,?,?)",
                  (tid, title, job_id, now, now))
    return {"id": tid, "title": title, "job_id": job_id, "updated_at": now}


def get_thread(thread_id: str) -> dict | None:
    init()
    with connect() as c:
        r = c.execute("SELECT * FROM assistant_threads WHERE id=?", (thread_id,)).fetchone()
    return _thread(r) if r else None


def set_job(thread_id: str, job_id: str) -> None:
    with connect() as c:
        c.execute("UPDATE assistant_threads SET job_id=? WHERE id=?", (job_id, thread_id))


def add_message(thread_id: str, role: str, text: str) -> dict:
    now = _now()
    with connect() as c:
        cur = c.execute("INSERT INTO assistant_messages (thread_id, role, text, created_at) VALUES (?,?,?,?)",
                        (thread_id, role, text, now))
        c.execute("UPDATE assistant_threads SET updated_at=? WHERE id=?", (now, thread_id))
        r = c.execute("SELECT * FROM assistant_messages WHERE id=?", (cur.lastrowid,)).fetchone()
    return _msg(r)


def messages(thread_id: str, last: int | None = None) -> list[dict]:
    init()
    with connect() as c:
        if last:
            rows = c.execute("SELECT * FROM (SELECT * FROM assistant_messages WHERE thread_id=? "
                             "ORDER BY id DESC LIMIT ?) ORDER BY id", (thread_id, last)).fetchall()
        else:
            rows = c.execute("SELECT * FROM assistant_messages WHERE thread_id=? ORDER BY id",
                             (thread_id,)).fetchall()
    return [_msg(r) for r in rows]


def list_threads(limit: int = LIST_LIMIT) -> list[dict]:
    init()
    with connect() as c:
        rows = c.execute("SELECT * FROM assistant_threads ORDER BY updated_at DESC LIMIT ?", (limit,)).fetchall()
    return [_thread(r) for r in rows]


def delete_thread(thread_id: str) -> bool:
    init()
    with connect() as c:
        c.execute("DELETE FROM assistant_messages WHERE thread_id=?", (thread_id,))
        cur = c.execute("DELETE FROM assistant_threads WHERE id=?", (thread_id,))
    return cur.rowcount > 0
