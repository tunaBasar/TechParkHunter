"""Telefon oturum kontrolü özeti: kullanıcının tph.db'sinde `check_log`, son 50 kayıt.

Çerez değeri, sorgu dizesi ve sayfa içeriği yazılmaz: yalnız site, sonuç, neden, alan adı, yol ve bayraklar.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone

from app.platform.db import connect

KEEP = 50
FLAG_KEYS = ("password", "email", "form", "challenge", "settled", "cookie")
CREATE_SQL = """CREATE TABLE IF NOT EXISTS check_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, site TEXT NOT NULL, result TEXT NOT NULL,
    reason TEXT NOT NULL, final_host TEXT NOT NULL, final_path TEXT NOT NULL, flags TEXT NOT NULL,
    markers TEXT NOT NULL DEFAULT '[]')"""
MARKER_RE = re.compile(r"(in|out):[a-z0-9_]{1,40}")


def clean_markers(m) -> list[str]:
    """Bulunan işaret adları ("in:profile_area"); sayfa metni değil. En çok 12."""
    if not isinstance(m, list):
        return []
    return [x for x in m if isinstance(x, str) and MARKER_RE.fullmatch(x)][:12]


def _ensure(c) -> None:
    c.execute(CREATE_SQL)
    cols = {r[1] for r in c.execute("PRAGMA table_info(check_log)").fetchall()}
    if "markers" not in cols:
        c.execute("ALTER TABLE check_log ADD COLUMN markers TEXT NOT NULL DEFAULT '[]'")


def clean_host(h: str) -> str:
    h = re.sub(r"^[a-z]+://", "", (h or "").strip().lower())
    h = re.split(r"[/?#:@]", h)[0]
    return h if re.fullmatch(r"[a-z0-9.-]{1,253}", h) else ""


def clean_path(p: str) -> str:
    p = re.split(r"[?#;]", (p or "").strip())[0]
    if re.match(r"^[a-z]+://", p, re.I):
        p = "/" + p.split("/", 3)[3] if p.count("/") >= 3 else "/"
    return p[:300]


def clean_flags(f: dict | None) -> dict:
    f = f if isinstance(f, dict) else {}
    return {k: (f[k] if isinstance(f.get(k), bool) else None) for k in FLAG_KEYS}


def add(site: str, result: str, reason: str, final_host: str, final_path: str, flags: dict | None,
        markers: list | None = None) -> dict:
    row = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "site": site, "result": result,
           "reason": (reason or "")[:120], "final_host": clean_host(final_host), "final_path": clean_path(final_path),
           "flags": clean_flags(flags), "markers": clean_markers(markers)}
    with connect() as c:
        _ensure(c)
        c.execute("INSERT INTO check_log (at, site, result, reason, final_host, final_path, flags, markers) VALUES (?,?,?,?,?,?,?,?)",
                  (row["at"], site, result, row["reason"], row["final_host"], row["final_path"], json.dumps(row["flags"]),
                   json.dumps(row["markers"])))
        c.execute("DELETE FROM check_log WHERE id NOT IN (SELECT id FROM check_log ORDER BY id DESC LIMIT ?)", (KEEP,))
    return row


def recent() -> list[dict]:
    with connect() as c:
        _ensure(c)
        rows = c.execute("SELECT * FROM check_log ORDER BY id DESC LIMIT ?", (KEEP,)).fetchall()
    return [{"at": r["at"], "site": r["site"], "result": r["result"], "reason": r["reason"], "final_host": r["final_host"],
             "final_path": r["final_path"], "flags": json.loads(r["flags"]), "markers": json.loads(r["markers"] or "[]")} for r in rows]
