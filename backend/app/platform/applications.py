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
        have = {r[1] for r in c.execute("PRAGMA table_info(applications)")}
        for col in ("stage", "stage_changed_at", "stage_note"):
            if col not in have:
                c.execute(f"ALTER TABLE applications ADD COLUMN {col} TEXT DEFAULT ''")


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


_LEGAL = {"as", "a", "s", "ltd", "sti", "inc", "bv", "llc", "gmbh", "co", "corp", "limited", "anonim", "sirketi",
          "san", "tic", "ve"}


def normalize_company(name: str) -> str:
    from app.ats.engine import fold

    s = re.sub(r"[^\w\s]", " ", fold(name or "").lower())
    toks = [t for t in s.split() if t not in _LEGAL]
    return " ".join(toks) or (name or "").strip().lower()


def _packet_index(c) -> dict[str, list[dict]]:
    try:
        rows = c.execute("SELECT id, job_id, company, title, applied_at, created_at FROM packets").fetchall()
    except sqlite3.OperationalError:
        return {}
    idx: dict[str, list[dict]] = {}
    for r in rows:
        idx.setdefault(normalize_company(r["company"]), []).append(dict(r))
    return idx


def _match_packet(app: dict, idx: dict[str, list[dict]]) -> str | None:
    from app.ats.engine import fold

    cands = idx.get(normalize_company(app.get("company", "")))
    if not cands:
        return None
    pos = fold(app.get("position", "") or "").lower().strip()
    cands = sorted(cands, key=lambda p: (
        bool(pos) and fold(p.get("title") or "").lower().strip() == pos,
        bool(p.get("applied_at")), p.get("created_at") or ""), reverse=True)
    return cands[0]["id"]


STAGES = ("applied", "replied", "interview", "offer", "rejected", "withdrawn")
# Grup aşaması: en ileri olan kazanır (geri çekilen en geride, ret başvurudan sonra, yanıt/mülakat/teklif ileri).
_STAGE_RANK = {"withdrawn": 0, "applied": 1, "rejected": 2, "replied": 3, "interview": 4, "offer": 5}

# (desen, aşama) sırayla denenir; ilk eşleşen kazanır. Bilinmeyen -> applied.
_STAGE_MAP = [
    (r"cevap yok|yanıt yok|yanit yok|no response|no reply|awaiting", "applied"),
    (r"geri çek|geri cek|withdr|vazgeç|vazgec|iptal|cancel", "withdrawn"),
    (r"teklif|offer|accepted|kabul|işe alın|ise alin|hired", "offer"),
    (r"mülakat|mulakat|interview|görüşme|gorusme|case study|teknik test|assessment", "interview"),
    (r"\bred\b|reddedil|\bret\b|reject|olumsuz|declin|elendi|not selected|unsuccessful", "rejected"),
    (r"cevap|yanıt|yanit|repl|respon|geri dönüş|geri donus", "replied"),
]


def derive_stage(status: str) -> str:
    """Serbest metin durumdan aşama. Bilinmeyen/boş -> applied."""
    s = (status or "").replace("İ", "i").lower()
    for pat, stage in _STAGE_MAP:
        if re.search(pat, s):
            return stage
    return "applied"


def row_stage(row: dict) -> str:
    manual = (row.get("stage") or "").strip()
    return manual if manual in STAGES else derive_stage(row.get("status", ""))


def set_stage(app_id: int, stage: str, note: str | None = None, db_path: str | None = None) -> bool:
    """Elle aşama değişikliği; kayıt yoksa False."""
    from datetime import datetime, timezone

    init(db_path)
    now = datetime.now(timezone.utc).isoformat()
    with connect(db_path) as c:
        cur = c.execute("UPDATE applications SET stage=?, stage_changed_at=?, stage_note=COALESCE(?, stage_note) WHERE id=?",
                        (stage, now, note, app_id))
        return cur.rowcount > 0


def list_applications(db_path: str | None = None) -> list[dict]:
    init(db_path)
    with connect(db_path) as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM applications ORDER BY applied_at DESC, id DESC")]
        idx = _packet_index(c)
    for r in rows:
        r["packet_id"] = _match_packet(r, idx)
        r["stage"] = row_stage(r)
    return rows


def _status_rank(status: str) -> int:
    s = (status or "").lower()
    if re.search(r"mülakat|mulakat|interview|teklif|offer", s):
        return 5
    if re.search(r"red|reject", s):
        return 4
    if re.search(r"gönderil|gonderil|başvuruldu|basvuruldu|applied|sent|replied|yanıt", s):
        return 3
    if "packet_ready" in s or "paket" in s:
        return 2
    if "shortlist" in s or "liste" in s:
        return 1
    return 1 if s and s not in ("skipped", "geçildi") else 0


def group_applications(rows: list[dict]) -> list[dict]:
    groups: dict[str, dict] = {}
    for r in rows:
        key = normalize_company(r.get("company", ""))
        g = groups.setdefault(key, {"company": r.get("company", ""), "positions": [], "channels": [],
                                    "status": "", "first_applied_at": "", "last_applied_at": "",
                                    "count": 0, "items": [], "_rank": -1, "stage": "applied", "_srank": -1})
        g["items"].append(r)
        g["count"] += 1
        pos = (r.get("position") or "").strip()
        if pos and pos not in g["positions"]:
            g["positions"].append(pos)
        ch = (r.get("channel") or "").strip()
        if ch and ch not in g["channels"]:
            g["channels"].append(ch)
        rk = _status_rank(r.get("status", ""))
        if rk > g["_rank"]:
            g["_rank"], g["status"] = rk, r.get("status", "")
        st = r.get("stage") or row_stage(r)
        if _STAGE_RANK[st] > g["_srank"]:
            g["_srank"], g["stage"] = _STAGE_RANK[st], st
        d = r.get("applied_at") or ""
        if d:
            if not g["first_applied_at"] or d < g["first_applied_at"]:
                g["first_applied_at"] = d
            if d > g["last_applied_at"]:
                g["last_applied_at"] = d
    out = list(groups.values())
    for g in out:
        g.pop("_rank")
        g.pop("_srank")
    out.sort(key=lambda g: g["last_applied_at"], reverse=True)
    return out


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


def _channel_of(durum: str) -> str:
    """'ATS' sütunu puandır, kanal değil; kanal Durum metninden çıkarılır."""
    d = (durum or "").lower()
    if "linkedin" in d or "kolay başvuru" in d:
        return "linkedin"
    if "e-posta" in d or "eposta" in d or "mail" in d:
        return "email"
    return ""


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
            "applied_at": cell(r, "tarih"), "channel": _channel_of(cell(r, "durum")) or ("" if cell(r, "ats").isdigit() else cell(r, "ats")),
            "cv_path": cell(r, "gönderilen cv"), "status": cell(r, "durum"),
            "notes": f"ATS: {cell(r, 'ats')}" if cell(r, "ats").isdigit() else "",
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
