"""Betikler için ortak yardımcılar: DB/JSON okuma-yazma ve yazılım filtresi."""

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from app.config import settings
from app.storage.json_store import JsonStore
from app.storage.models import Company

BACKEND_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BACKEND_DIR / settings.DATABASE_URL
COMPANIES_DIR = BACKEND_DIR / settings.DATA_DIR / "companies"
OUTBOX_DIR = BACKEND_DIR / settings.DATA_DIR / "outbox"

# Kullanıcı İstanbul'da çalışmak istemiyor: bu kaynaklar hiç hedeflenmez.
EXCLUDED_SOURCES = {"itu_ari", "teknopark_istanbul"}

STRONG_SOFT = [
    "YAZILIM", "BİLİŞİM", "BILISIM", "SOFTWARE", "BİLGİSAYAR", "DİJİTAL", "DIGITAL",
    "YAPAY ZEKA", "SİBER", "CYBER", "WEB", "MOBİL", "MOBILE", "BULUT", "CLOUD",
    "VERİ ANALİ", "DATA", "SAAS", "OYUN", "GAME", "İNTERNET", "E-TİCARET",
]
WEAK_SOFT = [
    "TEKNOLOJİ", "TECHNOLOG", "TECH", "ELEKTRONİK", "OTOMASYON", "ROBOT", "IOT",
    "NESNELERİN", "AR-GE", "ARGE", "İNOVASYON", "SİSTEM", "SAVUNMA", "HAVACILIK",
    "TELEKOM", "İLETİŞİM", "FİNTEK", "FINTECH",
]
NON_SOFT = [
    "MEDİKAL", "SAĞLIK", "GIDA", "TARIM", "KİMYA", "İNŞAAT", "BİYO", "İLAÇ",
    "TEKSTİL", "KOZMETİK", "MAKİNA", "MAKİNE", "MOBİLYA", "MADEN", "EĞİTİM VE DANIŞMANLIK",
    "VETERİNER", "HAYVAN", "TOHUM", "GÜBRE", "YAPI", "MİMARLIK", "ÇEVRE",
]


def tr_upper(text: str) -> str:
    return (text or "").replace("i", "İ").replace("ı", "I").upper()


def is_software_company(c: dict) -> bool:
    blob = tr_upper(" ".join(str(c.get(k) or "") for k in (
        "name", "sector", "sector_tags", "description")))
    if any(k in blob for k in STRONG_SOFT):
        return True
    if any(k in blob for k in NON_SOFT):
        return False
    return any(k in blob for k in WEAK_SOFT)


def has_website(c: dict) -> bool:
    """Bazı kaynaklarda boş site '#' olarak kaydedilmiş; gerçek URL mi?"""
    w = (c.get("website") or "").strip()
    return w.startswith("http") or ("." in w and " " not in w and w != "#")


def db_connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def load_companies(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute("SELECT * FROM companies").fetchall()
    out = []
    for r in rows:
        d = dict(r)
        try:
            d["sector_tags"] = json.loads(d.get("sector_tags") or "[]")
        except (TypeError, ValueError):
            d["sector_tags"] = []
        out.append(d)
    return out


def contacted_emails(companies: list[dict]) -> set[str]:
    """Daha önce başvuru yapılmış (applied vb.) şirketlerin e-postaları."""
    return {
        (c.get("contact_email") or "").strip().lower()
        for c in companies
        if c.get("application_status") != "not_applied" and c.get("contact_email")
    }


def to_company(c: dict) -> Company:
    fields = {k: c.get(k) for k in Company.model_fields if k in c}
    fields["notes"] = fields.get("notes") or ""
    return Company(**fields)


def update_company(conn: sqlite3.Connection, company: dict, fields: dict) -> None:
    """Hem SQLite'ı hem de data/companies/{source}.json'u günceller."""
    now = datetime.now(timezone.utc).isoformat()
    sets = ", ".join(f"{k} = ?" for k in fields)
    conn.execute(
        f"UPDATE companies SET {sets}, updated_at = ? WHERE id = ?",
        [*fields.values(), now, company["id"]],
    )
    conn.commit()
    if company.get("source"):
        JsonStore(str(COMPANIES_DIR)).update_company(company["source"], company["id"], fields)
