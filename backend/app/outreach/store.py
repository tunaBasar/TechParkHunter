"""Onay kuyruğu, bulunan kişiler ve küçük durum deposu (platform SQLite'ı)."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from typing import Any

from app.platform.db import connect

TYPES = ("email", "linkedin_invite", "linkedin_message")
PENDING = ("draft", "approved", "sending", "failed")

CREATE_SQL = [
    """CREATE TABLE IF NOT EXISTS outreach_queue (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        type TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'draft',
        job_id TEXT DEFAULT '',
        job_title TEXT DEFAULT '',
        company TEXT DEFAULT '',
        company_key TEXT DEFAULT '',
        tk_company_id TEXT DEFAULT '',
        contact_name TEXT DEFAULT '',
        contact_title TEXT DEFAULT '',
        to_addr TEXT DEFAULT '',
        profile_url TEXT DEFAULT '',
        subject TEXT DEFAULT '',
        body TEXT DEFAULT '',
        attachment TEXT DEFAULT '',
        without_note INTEGER DEFAULT 0,
        warnings TEXT DEFAULT '[]',
        error TEXT DEFAULT '',
        lang TEXT DEFAULT 'tr',
        dedupe_key TEXT DEFAULT '',
        created_at TEXT,
        approved_at TEXT DEFAULT '',
        sent_at TEXT DEFAULT '',
        sent_day TEXT DEFAULT '',
        reply_at TEXT DEFAULT '',
        updated_at TEXT,
        campaign TEXT DEFAULT '',
        review TEXT DEFAULT '',
        draft_source TEXT DEFAULT ''
    )""",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_oq_dedupe ON outreach_queue(dedupe_key) WHERE dedupe_key != ''",
    """CREATE TABLE IF NOT EXISTS outreach_contacts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        job_id TEXT NOT NULL,
        kind TEXT NOT NULL,
        name TEXT DEFAULT '',
        title TEXT DEFAULT '',
        profile_url TEXT DEFAULT '',
        email TEXT DEFAULT '',
        website TEXT DEFAULT '',
        tk_company_id TEXT DEFAULT '',
        source TEXT DEFAULT '',
        found_at TEXT,
        UNIQUE(job_id, kind, profile_url, email)
    )""",
    "CREATE TABLE IF NOT EXISTS outreach_state (key TEXT PRIMARY KEY, value_json TEXT NOT NULL)",
    """CREATE TABLE IF NOT EXISTS outreach_inbox (
        message_id TEXT PRIMARY KEY,
        kind TEXT, address TEXT, item_id INTEGER, subject TEXT, received_at TEXT, processed_at TEXT
    )""",
]

EDITABLE = {"subject", "body", "without_note", "to_addr"}


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def today() -> str:
    return datetime.now().astimezone().date().isoformat()


def init(db_path: str | None = None) -> None:
    with connect(db_path) as c:
        for sql in CREATE_SQL:
            c.execute(sql)
        cols = {r[1] for r in c.execute("PRAGMA table_info(outreach_queue)")}
        # Teknokent kampanyası: park slug'ı, bağımsız inceleme sonucu (JSON), "ai" | "template"
        # Humanize: önceki gövde (Geri al), humanize zamanı, otomatik humanize durumu
        for col in ("campaign", "review", "draft_source", "prev_body", "humanized_at", "humanize_state"):
            if col not in cols:
                c.execute(f"ALTER TABLE outreach_queue ADD COLUMN {col} TEXT DEFAULT ''")
        icols = {r[1] for r in c.execute("PRAGMA table_info(outreach_inbox)")}
        if "snippet" not in icols:  # gelen cevabın ilk 300 karakteri (asistan bağlamı)
            c.execute("ALTER TABLE outreach_inbox ADD COLUMN snippet TEXT DEFAULT ''")


def _row(r: sqlite3.Row | None) -> dict | None:
    if r is None:
        return None
    d = dict(r)
    d["warnings"] = json.loads(d.get("warnings") or "[]")
    d["without_note"] = bool(d.get("without_note"))
    d["campaign_park"] = d.get("campaign") or ""
    d["campaign"] = bool(d["campaign_park"])
    d["review"] = json.loads(d["review"]) if d.get("review") else None
    d["draft_source"] = d.get("draft_source") or ""
    d["prev_body"] = d.get("prev_body") or ""
    d["humanized_at"] = d.get("humanized_at") or ""
    d["humanize_state"] = d.get("humanize_state") or ""
    d["can_revert"] = bool(d["prev_body"])
    d["to"] = d["to_addr"] or " · ".join(x for x in (d["contact_name"], d["contact_title"]) if x) or d["profile_url"]
    return d


def create_item(item: dict) -> int | None:
    """Aynı dedupe_key varsa None döner (ikinci kez taslak açılmaz)."""
    init()
    values = {
        "type": item["type"], "status": "draft", "job_id": "", "job_title": "", "company": "",
        "company_key": "", "tk_company_id": "", "contact_name": "", "contact_title": "",
        "to_addr": "", "profile_url": "", "subject": "", "body": "", "attachment": "",
        "without_note": 0, "lang": "tr", "dedupe_key": "", "campaign": "", "draft_source": "",
    }
    values.update({k: v for k, v in item.items() if k in values or k == "warnings"})
    values["warnings"] = json.dumps(item.get("warnings") or [], ensure_ascii=False)
    values["review"] = json.dumps(item["review"], ensure_ascii=False) if item.get("review") else ""
    values["without_note"] = int(bool(values["without_note"]))
    values["created_at"] = values["updated_at"] = now_iso()
    cols = ",".join(values)
    try:
        with connect() as c:
            cur = c.execute(f"INSERT INTO outreach_queue ({cols}) VALUES ({','.join('?' * len(values))})",
                            list(values.values()))
            return cur.lastrowid
    except sqlite3.IntegrityError:
        return None


def get(item_id: int) -> dict | None:
    init()
    with connect() as c:
        return _row(c.execute("SELECT * FROM outreach_queue WHERE id=?", (item_id,)).fetchone())


def list_items(type: str | None = None, statuses: tuple[str, ...] | None = None,
               job_id: str | None = None, campaign: bool | None = None) -> list[dict]:
    init()
    where, params = [], []
    if campaign is not None:
        where.append("COALESCE(campaign,'') != ''" if campaign else "COALESCE(campaign,'') = ''")
    if type:
        where.append("type=?"); params.append(type)
    if statuses:
        where.append(f"status IN ({','.join('?' * len(statuses))})"); params += list(statuses)
    if job_id:
        where.append("job_id=?"); params.append(job_id)
    clause = f"WHERE {' AND '.join(where)}" if where else ""
    with connect() as c:
        rows = c.execute(f"SELECT * FROM outreach_queue {clause} ORDER BY id", params).fetchall()
    return [_row(r) for r in rows]


def update(item_id: int, fields: dict) -> None:
    init()
    fields = dict(fields)
    if "warnings" in fields:
        fields["warnings"] = json.dumps(fields["warnings"], ensure_ascii=False)
    if "review" in fields:
        fields["review"] = json.dumps(fields["review"], ensure_ascii=False) if fields["review"] else ""
    if "without_note" in fields:
        fields["without_note"] = int(bool(fields["without_note"]))
    fields["updated_at"] = now_iso()
    sets = ", ".join(f"{k}=?" for k in fields)
    with connect() as c:
        c.execute(f"UPDATE outreach_queue SET {sets} WHERE id=?", [*fields.values(), item_id])


def transition(item_id: int, from_status: str, to_status: str, type: str | None = None,
               extra: dict | None = None) -> bool:
    """Atomik durum geçişi; satır beklenen durumda değilse False."""
    init()
    fields = {"status": to_status, "updated_at": now_iso(), **(extra or {})}
    sets = ", ".join(f"{k}=?" for k in fields)
    sql = f"UPDATE outreach_queue SET {sets} WHERE id=? AND status=?"
    params = [*fields.values(), item_id, from_status]
    if type:
        sql += " AND type=?"; params.append(type)
    with connect() as c:
        return c.execute(sql, params).rowcount == 1


def delete(item_id: int) -> None:
    with connect() as c:
        c.execute("DELETE FROM outreach_queue WHERE id=?", (item_id,))


def count_sent_today(type: str) -> int:
    init()
    with connect() as c:
        return c.execute("SELECT COUNT(*) FROM outreach_queue WHERE type=? AND sent_day=? "
                         "AND status IN ('sent','replied','bounced')", (type, today())).fetchone()[0]


def sent_addresses() -> set[str]:
    init()
    with connect() as c:
        rows = c.execute("SELECT to_addr FROM outreach_queue WHERE type='email' AND to_addr != '' "
                         "AND status IN ('sent','replied','bounced')").fetchall()
    return {r[0].lower() for r in rows}


def duplicate_exists(type: str, *, address: str = "", profile_url: str = "", company_key: str = "",
                     exclude_id: int | None = None) -> str | None:
    """Aynı adres/profil ya da (mail için) aynı şirket için başka açık/gönderilmiş öğe varsa nedeni."""
    init()
    live = ("draft", "approved", "sending", "sent", "replied", "bounced")
    with connect() as c:
        def q(sql, *p):
            sql += " AND status IN (%s)" % ",".join("?" * len(live))
            if exclude_id:
                sql += " AND id != ?"
                return c.execute(sql, [*p, *live, exclude_id]).fetchone()
            return c.execute(sql, [*p, *live]).fetchone()
        if address and q("SELECT id FROM outreach_queue WHERE type=? AND lower(to_addr)=?", type, address.lower()):
            return f"{address} için kuyrukta ya da geçmişte zaten bir mail var."
        if profile_url and q("SELECT id FROM outreach_queue WHERE type=? AND profile_url=?", type, profile_url):
            return "Bu kişiye zaten davet hazırlanmış ya da gönderilmiş."
        if type == "email" and company_key and q(
                "SELECT id FROM outreach_queue WHERE type='email' AND company_key=?", company_key):
            return "Bu şirket için kuyrukta ya da geçmişte zaten bir mail var."
    return None


# ---- kişiler ----

def save_contacts(job_id: str, contacts: list[dict]) -> None:
    init()
    with connect() as c:
        for k in contacts:
            c.execute(
                "INSERT OR IGNORE INTO outreach_contacts (job_id, kind, name, title, profile_url, email, "
                "website, tk_company_id, source, found_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (job_id, k["kind"], k.get("name", ""), k.get("title", ""), k.get("profile_url", ""),
                 (k.get("email") or "").lower(), k.get("website", ""), k.get("tk_company_id", ""),
                 k.get("source", ""), now_iso()))


def load_contacts(job_id: str) -> list[dict]:
    init()
    with connect() as c:
        return [dict(r) for r in c.execute("SELECT * FROM outreach_contacts WHERE job_id=? ORDER BY id", (job_id,))]


# ---- durum ----

def get_state(key: str, default: Any = None) -> Any:
    init()
    with connect() as c:
        r = c.execute("SELECT value_json FROM outreach_state WHERE key=?", (key,)).fetchone()
    return json.loads(r[0]) if r else default


def set_state(key: str, value: Any) -> None:
    init()
    with connect() as c:
        c.execute("INSERT INTO outreach_state (key, value_json) VALUES (?,?) "
                  "ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json",
                  (key, json.dumps(value, ensure_ascii=False)))
