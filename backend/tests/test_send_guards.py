"""Tekrar gönderimi önleyen korumaların testleri: outbox geçmişi, arayüzün
send-email uç noktası ve send_batch prepare."""

import argparse
import asyncio
import json
import sqlite3
from datetime import datetime, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.deps import get_db, get_email_service, get_json_store, get_settings
from app.api.routes import ai
from app.config import Settings
from app.email.history import blocked_reason, load_sent_history, record_sent
from app.storage.db import DatabaseManager
from app.storage.json_store import JsonStore
from app.storage.models import Company, ScrapedData

SOURCE = "test_park"


def _write_outbox(outbox, name, items):
    outbox.mkdir(parents=True, exist_ok=True)
    (outbox / name).write_text(json.dumps(items), encoding="utf-8")


def test_sent_history_only_counts_items_with_sent_at(tmp_path):
    _write_outbox(tmp_path, "outbox_1.json", [
        {"id": "a", "to": "IK@A.com", "sent_at": "2026-11-18T10:00:00"},
        {"id": "b", "to": "info@b.com", "sent_at": None},
    ])
    (tmp_path / "outbox_broken.json").write_text("{not json", encoding="utf-8")

    emails, ids = load_sent_history(tmp_path)

    assert emails == {"ik@a.com"}
    assert ids == {"a"}


def test_blocked_reason_checks_history_bounced_and_hold(tmp_path):
    _write_outbox(tmp_path, "outbox_1.json", [{"id": "a", "to": "ik@a.com", "sent_at": "x"}])
    (tmp_path / "bounced.txt").write_text("dead@c.com\n", encoding="utf-8")
    (tmp_path / "hold.txt").write_text("# yorum\nwait@d.com   # neden\n", encoding="utf-8")

    assert blocked_reason(tmp_path, "z", "IK@a.com")
    assert blocked_reason(tmp_path, "a", "new@a.com")
    assert "geri döndü" in blocked_reason(tmp_path, "z", "dead@c.com")
    assert "bekletiliyor" in blocked_reason(tmp_path, "z", "wait@d.com")
    assert blocked_reason(tmp_path, "z", "fresh@e.com") is None


# --- arayüzün send-email uç noktası --------------------------------------


class FakeEmailService:
    is_configured = True

    def __init__(self):
        self.sent = []

    async def send_email(self, to, subject, body, attachments=None, from_name=None):
        self.sent.append({"to": to, "subject": subject, "body": body,
                          "attachments": attachments, "from_name": from_name})


@pytest.fixture
def api_env(tmp_path, monkeypatch):
    # Eski kişisel şablon ürün uçlarında kapalıdır. Burada yalnız tekrar gönderim
    # korumalarını sahte mailer ile izole sınarız.
    monkeypatch.setattr(ai, "_legacy_template_owner_only", lambda: None)
    data_dir = tmp_path / "data"
    cv = tmp_path / "CV.pdf"
    cv.write_bytes(b"%PDF-1.4 test")
    settings = Settings(_env_file=None, DATA_DIR=str(data_dir), CV_PATH=str(cv),
                        GMAIL_ADDRESS="me@example.org", GMAIL_APP_PASSWORD="x")
    db = DatabaseManager(str(tmp_path / "t.db"))
    store = JsonStore(str(data_dir / "companies"))
    mailer = FakeEmailService()

    companies = [
        Company(id=f"{SOURCE}_acme", name="ACME YAZILIM A.Ş.", source=SOURCE,
                source_name="Test Park", contact_email="ik@acme.com.tr", notes="eski not"),
        Company(id=f"{SOURCE}_beta", name="Beta Bilişim", source=SOURCE,
                source_name="Test Park", contact_email="ik@beta.com"),
    ]
    data = ScrapedData(source=SOURCE, source_name="Test Park",
                       scraped_at=datetime.now(timezone.utc),
                       total_companies=len(companies), companies=companies)

    async def seed():
        await db.init_db()
        await db.upsert_companies(data)

    asyncio.run(seed())
    store.save_scraped_data(data)

    app = FastAPI()
    app.include_router(ai.router, prefix="/api/ai")
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_json_store] = lambda: store
    app.dependency_overrides[get_email_service] = lambda: mailer
    return TestClient(app), mailer, db, store, data_dir, cv


def test_send_email_attaches_cv_marks_applied_and_blocks_second_send(api_env):
    client, mailer, db, store, data_dir, _cv = api_env
    cid = f"{SOURCE}_acme"

    preview = client.get(f"/api/ai/email-preview/{cid}").json()
    assert preview["to"] == "ik@acme.com.tr"
    assert preview["cv_found"] is True
    assert preview["blocked_reason"] is None
    assert preview["warnings"] == []

    res = client.post("/api/ai/send-email", json={"company_id": cid})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["application_status"] == "applied"
    assert body["notes"].startswith("eski not | ")

    assert len(mailer.sent) == 1
    sent = mailer.sent[0]
    assert sent["attachments"][0] == (b"%PDF-1.4 test", "CV.pdf")
    assert sent["subject"] == preview["subject"]
    assert sent["body"] == preview["body"]

    row = asyncio.run(db.get_company(cid))
    assert row["application_status"] == "applied"
    json_company = next(c for c in store.load_scraped_data(SOURCE).companies if c.id == cid)
    assert json_company.application_status == "applied"
    emails, ids = load_sent_history(data_dir / "outbox")
    assert "ik@acme.com.tr" in emails and cid in ids

    again = client.post("/api/ai/send-email", json={"company_id": cid})
    assert again.status_code == 409
    assert len(mailer.sent) == 1


def test_send_email_blocks_address_already_in_outbox_even_if_not_applied(api_env):
    client, mailer, _db, _store, data_dir, _cv = api_env
    record_sent(data_dir / "outbox", {"id": "other", "to": "ik@beta.com"})

    res = client.post("/api/ai/send-email", json={"company_id": f"{SOURCE}_beta"})
    assert res.status_code == 409
    assert mailer.sent == []

    forced = client.post("/api/ai/send-email",
                         json={"company_id": f"{SOURCE}_beta", "force": True})
    assert forced.status_code == 200
    assert len(mailer.sent) == 1


def test_send_email_refuses_without_cv(api_env):
    client, mailer, _db, _store, _data_dir, cv = api_env
    cv.unlink()
    res = client.post("/api/ai/send-email", json={"company_id": f"{SOURCE}_acme"})
    assert res.status_code == 400
    assert "CV" in res.json()["detail"]
    assert mailer.sent == []


def test_address_warnings_flag_theme_and_support_addresses():
    from app.email.checks import DOMAIN_MISMATCH, ROLE_BAD, address_warnings

    assert address_warnings("ik@acme.com.tr", "ACME YAZILIM A.Ş.", "https://acme.com.tr") == []
    assert address_warnings("info@acme.io", "ACME YAZILIM", None) == []
    assert address_warnings(
        "support@rstheme.com", "A2INNOWAVE YAZILIM", "https://a2innowave.com"
    ) == [DOMAIN_MISMATCH, ROLE_BAD]


# --- send_batch prepare ---------------------------------------------------


def test_prepare_skips_addresses_already_sent_in_any_outbox(tmp_path, monkeypatch):
    from scripts import send_batch

    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE companies (id TEXT, name TEXT, source TEXT, source_name TEXT,"
                 " sector TEXT, sector_tags TEXT, description TEXT, website TEXT,"
                 " contact_email TEXT, detail_url TEXT, application_status TEXT, notes TEXT)")
    rows = [
        ("depark_acme", "ACME YAZILIM", "ik@acme.com.tr"),
        ("depark_beta", "BETA YAZILIM", "ik@beta.com"),
    ]
    for cid, name, email in rows:
        conn.execute("INSERT INTO companies VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                     (cid, name, "depark", "DEPARK", None, "[]", None,
                      f"https://{email.split('@')[1]}", email, None, "not_applied", ""))

    outbox = tmp_path / "outbox"
    # Durum bir şekilde not_applied'a dönmüş ama bu adrese daha önce yazılmış.
    _write_outbox(outbox, "outbox_20261118_1420.json",
                  [{"id": "depark_acme", "to": "ik@acme.com.tr", "sent_at": "2026-11-18"}])
    monkeypatch.setattr(send_batch, "OUTBOX_DIR", outbox)
    monkeypatch.setattr(send_batch, "db_connect", lambda: conn)

    send_batch.prepare(argparse.Namespace(sources=None, all_sectors=True))

    new_files = [p for p in outbox.glob("outbox_*.json") if p.name != "outbox_20261118_1420.json"]
    assert len(new_files) == 1
    items = json.loads(new_files[0].read_text(encoding="utf-8"))
    assert [it["to"] for it in items] == ["ik@beta.com"]
