"""Başvuru geçmişi tablosu ve içe aktarıcılar (saf ayrıştırıcılar)."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from pathlib import Path

from app.platform.db import connect

COLUMNS = ["company", "position", "channel", "location", "applied_at", "status",
           "notes", "source_ref", "cv_path"]

CREATE_SQL = """
CREATE TABLE IF NOT EXISTS applications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    company TEXT NOT NULL,
    position TEXT DEFAULT '',
    channel TEXT DEFAULT '',
    location TEXT DEFAULT '',
    applied_at TEXT DEFAULT '',
    status TEXT DEFAULT '',
    notes TEXT DEFAULT '',
    source_ref TEXT DEFAULT '',
    cv_path TEXT DEFAULT ''
);
"""


def init(db_path: str | None = None) -> None:
    with connect(db_path) as c:
        c.execute(CREATE_SQL)
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_app_ref ON applications(source_ref) WHERE source_ref != ''")


def _ref(kind: str, *parts: str) -> str:
    h = hashlib.sha1("|".join(p.strip().lower() for p in parts).encode()).hexdigest()[:16]
    return f"{kind}:{h}"


def insert_records(records: list[dict], db_path: str | None = None) -> int:
    """source_ref çakışanları atlar; eklenen sayıyı döner."""
    init(db_path)
    n = 0
    with connect(db_path) as c:
        for r in records:
            row = {k: r.get(k, "") or "" for k in COLUMNS}
            try:
                c.execute(f"INSERT INTO applications ({','.join(COLUMNS)}) VALUES ({','.join('?' * len(COLUMNS))})",
                          [row[k] for k in COLUMNS])
                n += 1
            except sqlite3.IntegrityError:
                pass
    return n


def list_applications(db_path: str | None = None) -> list[dict]:
    init(db_path)
    with connect(db_path) as c:
        rows = c.execute("SELECT * FROM applications ORDER BY applied_at DESC, id DESC").fetchall()
    return [dict(r) for r in rows]


# ---- ayrıştırıcılar ----

def _table_rows(text: str) -> list[list[str]]:
    rows = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if all(re.fullmatch(r":?-{2,}:?", c) or c == "" for c in cells):
            continue
        rows.append(cells)
    return rows


def _header_index(rows: list[list[str]], required: str) -> int:
    for i, r in enumerate(rows):
        if any(c.lower() == required.lower() for c in r):
            return i
    return -1


def parse_company_status_table(text: str) -> list[dict]:
    """(a) '| Şirket | Durum |' tablosu."""
    rows = _table_rows(text)
    h = _header_index(rows, "Şirket")
    if h < 0:
        return []
    head = [c.lower() for c in rows[h]]
    ci, si = head.index("şirket"), head.index("durum") if "durum" in head else -1
    out = []
    for r in rows[h + 1:]:
        if len(r) <= ci or not r[ci]:
            continue
        status = r[si] if 0 <= si < len(r) else ""
        out.append({"company": r[ci], "status": status, "channel": "",
                    "source_ref": _ref("tablo", r[ci])})
    return out


def parse_basvuru_kaydi(text: str) -> list[dict]:
    """(b) '| Tarih | Şirket | Pozisyon | Yer | ATS | Gönderilen CV | Durum |'."""
    rows = _table_rows(text)
    h = _header_index(rows, "Şirket")
    if h < 0:
        return []
    head = [c.lower() for c in rows[h]]

    def idx(name):
        return head.index(name) if name in head else -1

    ix = {k: idx(k) for k in ["tarih", "şirket", "pozisyon", "yer", "ats", "gönderilen cv", "durum"]}

    def cell(r, k):
        i = ix[k]
        return r[i] if 0 <= i < len(r) else ""

    out = []
    for r in rows[h + 1:]:
        company = cell(r, "şirket")
        if not company:
            continue
        out.append({
            "company": company, "position": cell(r, "pozisyon"), "location": cell(r, "yer"),
            "applied_at": cell(r, "tarih"), "channel": cell(r, "ats"),
            "cv_path": cell(r, "gönderilen cv"), "status": cell(r, "durum"),
            "source_ref": _ref("kayit", cell(r, "tarih"), company, cell(r, "pozisyon")),
        })
    return out


def parse_teknopark_db(db_file: str) -> list[dict]:
    """(c) companies tablosunda application_status != not_applied olanlar (salt okunur)."""
    conn = sqlite3.connect(f"file:{db_file}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT id, name, source_name, application_status, notes, updated_at FROM companies "
            "WHERE application_status IS NOT NULL AND application_status != 'not_applied'").fetchall()
    finally:
        conn.close()
    return [{"company": r["name"], "channel": "teknopark", "location": r["source_name"] or "",
             "status": r["application_status"], "notes": r["notes"] or "",
             "applied_at": (r["updated_at"] or "")[:10], "source_ref": f"teknopark:{r['id']}"}
            for r in rows]


def parse_outbox_json(text: str) -> list[dict]:
    """(d) outbox_*.json: sent_at dolu kayıtlar."""
    try:
        items = json.loads(text)
    except ValueError:
        return []
    out = []
    for it in items if isinstance(items, list) else []:
        if not isinstance(it, dict) or not it.get("sent_at"):
            continue
        out.append({"company": it.get("name") or it.get("id", ""), "position": "",
                    "channel": "email", "location": it.get("source", ""),
                    "applied_at": str(it["sent_at"])[:10], "status": "gönderildi",
                    "notes": it.get("to", ""), "source_ref": f"outbox:{it.get('id') or it.get('to')}:{it['sent_at']}"})
    return [o for o in out if o["company"]]


def load_format(fmt: str, path: str) -> list[dict]:
    p = Path(path)
    if fmt == "company_table":
        return parse_company_status_table(p.read_text(encoding="utf-8"))
    if fmt == "basvuru_kaydi":
        return parse_basvuru_kaydi(p.read_text(encoding="utf-8"))
    if fmt == "teknopark_db":
        return parse_teknopark_db(str(p))
    if fmt == "outbox":
        files = sorted(p.glob("outbox_*.json")) if p.is_dir() else [p]
        return [r for f in files if ".before_" not in f.name for r in parse_outbox_json(f.read_text(encoding="utf-8"))]
    raise ValueError(f"Bilinmeyen biçim: {fmt}")
