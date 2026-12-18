"""Park kaydı: hazır site tanımları (app/scraping/sites/*.yaml) + uygulamadan eklenen parklar.

Eklenen park tanımları ve son tarama zamanı ortaktır (shared.db). Firmalar ortak listeden her
kullanıcının `companies` tablosuna dağıtılır; e-posta/cevap/geri dönüş sayıları kullanıcıya göredir.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from app.campaign.textutil import slugify
from app.platform import tenancy

SHARED_SQL = [
    """CREATE TABLE IF NOT EXISTS campaign_parks (
        slug TEXT PRIMARY KEY, name TEXT NOT NULL, city TEXT NOT NULL DEFAULT '',
        list_url TEXT NOT NULL, detail_pattern TEXT NOT NULL DEFAULT '',
        created_by INTEGER, created_at TEXT NOT NULL)""",
    "CREATE TABLE IF NOT EXISTS campaign_scans (slug TEXT PRIMARY KEY, last_scan_at TEXT NOT NULL)",
]
REPLY_NOTE = re.compile(r"cevap geldi|CEVAP:", re.I)
BOUNCE_NOTE = re.compile(r"geri döndü|GERİ DÖNDÜ", re.I)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def init_shared() -> None:
    tenancy.init_shared()
    with tenancy.shared_connect() as c:
        for sql in SHARED_SQL:
            c.execute(sql)


def _yaml_parks() -> list[dict]:
    from app.scraping.config_loader import list_available_sites, load_site_config

    out = []
    for s in list_available_sites():
        cfg = load_site_config(s["slug"])
        out.append({"slug": s["slug"], "name": s["name"], "city": s.get("city") or "",
                    "list_url": cfg.site.company_list_url, "detail_pattern": "", "custom": False,
                    "remote_only": bool(s.get("remote_only"))})
    return out


def _custom_parks() -> list[dict]:
    init_shared()
    with tenancy.shared_connect() as c:
        rows = c.execute("SELECT * FROM campaign_parks ORDER BY created_at").fetchall()
    return [{"slug": r["slug"], "name": r["name"], "city": r["city"], "list_url": r["list_url"],
             "detail_pattern": r["detail_pattern"], "custom": True, "remote_only": False,
             "created_by": r["created_by"]} for r in rows]


def all_parks() -> list[dict]:
    seen, out = set(), []
    for p in _yaml_parks() + _custom_parks():
        if p["slug"] not in seen:
            seen.add(p["slug"])
            out.append(p)
    return out


def get_park(slug: str) -> dict | None:
    return next((p for p in all_parks() if p["slug"] == slug), None)


def unique_slug(name: str) -> str:
    base = slugify(name)[:60] or "teknokent"
    return base


def save_park(name: str, city: str, list_url: str, detail_pattern: str, created_by: int | None) -> dict:
    """Yeni park tanımı. Aynı slug varsa ValueError."""
    init_shared()
    slug = unique_slug(name)
    if get_park(slug):
        raise ValueError(f"Bu adla bir teknokent zaten var ({slug}).")
    with tenancy.shared_connect() as c:
        c.execute("INSERT INTO campaign_parks (slug, name, city, list_url, detail_pattern, created_by, created_at) "
                  "VALUES (?,?,?,?,?,?,?)", (slug, name, city, list_url, detail_pattern, created_by, now_iso()))
    return get_park(slug)


def mark_scanned(slug: str) -> None:
    init_shared()
    with tenancy.shared_connect() as c:
        c.execute("INSERT INTO campaign_scans (slug, last_scan_at) VALUES (?,?) "
                  "ON CONFLICT(slug) DO UPDATE SET last_scan_at=excluded.last_scan_at", (slug, now_iso()))


def _last_scans() -> dict[str, str]:
    init_shared()
    with tenancy.shared_connect() as c:
        return {r["slug"]: r["last_scan_at"] for r in c.execute("SELECT * FROM campaign_scans")}


# ---- kullanıcının firmaları ----

def user_companies(sources: list[str] | None = None) -> list[dict]:
    """Kullanıcı DB'sindeki firmalar (başvuru durumu ve notlar kullanıcıya ait)."""
    from app.platform.db import default_db_path, open_conn
    from app.storage.db import CREATE_TABLE_SQL, ensure_company_columns

    conn = open_conn(default_db_path())
    conn.row_factory = sqlite3.Row
    try:
        conn.execute(CREATE_TABLE_SQL)
        ensure_company_columns(conn)
        conn.commit()
        if sources:
            rows = conn.execute(f"SELECT * FROM companies WHERE source IN ({','.join('?' * len(sources))}) "
                                "ORDER BY name", sources).fetchall()
        else:
            rows = conn.execute("SELECT * FROM companies ORDER BY name").fetchall()
    finally:
        conn.close()
    return [dict(r) for r in rows]


def bounced_addresses() -> set[str]:
    """Geri dönmüş adresler: gelen kutusu/log_reply kaydı (bounced.txt) + kuyrukta 'bounced'."""
    from app.config import settings
    from app.email.history import load_address_file
    from app.outreach import store

    out = load_address_file(Path(settings.DATA_DIR) / "outbox" / "bounced.txt")
    for it in store.list_items("email", ("bounced",)):
        if it["to_addr"]:
            out.add(it["to_addr"].lower())
    return out


def _queue_by_company() -> dict[str, list[dict]]:
    from app.outreach import store

    out: dict[str, list[dict]] = {}
    for it in store.list_items("email", ("sent", "replied", "bounced")):
        if it["tk_company_id"]:
            out.setdefault(it["tk_company_id"], []).append(it)
    return out


def park_counts() -> list[dict]:
    from app.campaign import companies as comp

    scans = _last_scans()
    companies = user_companies()
    queue = _queue_by_company()
    bounced = bounced_addresses()
    stats: dict[str, dict] = {}
    for c in companies:
        s = stats.setdefault(c["source"], {"firms": 0, "with_email": 0, "emailed": 0, "replied": 0, "bounced": 0,
                                           "unverified": 0})
        s["firms"] += 1
        if comp.is_unverified(c) or (c.get("email_warning") or "").strip():
            s["unverified"] += 1
        email = (c.get("contact_email") or "").strip().lower()
        if email:
            s["with_email"] += 1
        items = queue.get(c["id"], [])
        notes = c.get("notes") or ""
        if items or (c.get("application_status") or "not_applied") != "not_applied":
            s["emailed"] += 1
        if any(i["status"] == "replied" for i in items) or REPLY_NOTE.search(notes):
            s["replied"] += 1
        if any(i["status"] == "bounced" for i in items) or (email and email in bounced) or BOUNCE_NOTE.search(notes):
            s["bounced"] += 1
    out = []
    for p in all_parks():
        s = stats.get(p["slug"], {"firms": 0, "with_email": 0, "emailed": 0, "replied": 0, "bounced": 0,
                                  "unverified": 0})
        out.append({"slug": p["slug"], "name": p["name"], "city": p["city"], **s,
                    "last_scan_at": scans.get(p["slug"]), "custom": p["custom"]})
    return out
