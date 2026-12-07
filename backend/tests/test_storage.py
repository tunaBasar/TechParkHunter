"""Yeniden scrape'in takip bilgisini silmemesi ve tekrar eden id'lerin
birleştirilmesiyle ilgili testler (DB + JSON + birleştirme kuralları)."""

import asyncio
import json
import sqlite3
from datetime import datetime, timezone

from app.storage.db import DatabaseManager
from app.storage.json_store import JsonStore
from app.storage.merge import dedupe_companies, merge_company, merge_company_lists
from app.storage.models import ApplicationStatus, Company, ScrapedData

SOURCE = "test_park"


def _company(name: str, **kw) -> Company:
    cid = kw.pop("id", f"{SOURCE}_{name.lower().replace(' ', '_')}")
    return Company(id=cid, name=name, source=SOURCE, source_name="Test Park", **kw)


def _scraped(*companies: Company) -> ScrapedData:
    return ScrapedData(
        source=SOURCE,
        source_name="Test Park",
        scraped_at=datetime.now(timezone.utc),
        total_companies=len(companies),
        companies=list(companies),
    )


# --- merge kuralları ------------------------------------------------------


def test_merge_company_keeps_user_fields_and_takes_fresh_source_fields():
    old = _company(
        "Acme",
        description="eski",
        website="https://acme.com.tr",
        contact_email="ik@acme.com.tr",
        application_status=ApplicationStatus.APPLIED,
        notes="Kasım turu",
    )
    fresh = _company("Acme", description="yeni", website="#", contact_email=None)

    merged = merge_company(old, fresh)

    assert merged.application_status == ApplicationStatus.APPLIED
    assert merged.notes == "Kasım turu"
    assert merged.website == "https://acme.com.tr"
    assert merged.contact_email == "ik@acme.com.tr"
    assert merged.description == "yeni"


def test_merge_company_fills_empty_website_from_scrape():
    old = _company("Acme", website="#")
    fresh = _company("Acme", website="https://acme.io")
    assert merge_company(old, fresh).website == "https://acme.io"


def test_dedupe_merges_copies_and_keeps_most_advanced_status():
    first = _company("Acme", website=None, notes="")
    second = _company(
        "Acme", website="https://acme.io", application_status=ApplicationStatus.APPLIED,
        notes="gönderildi",
    )
    other = _company("Beta")

    result = dedupe_companies([first, other, second])

    assert [c.id for c in result] == [first.id, other.id]
    assert result[0].website == "https://acme.io"
    assert result[0].application_status == ApplicationStatus.APPLIED
    assert result[0].notes == "gönderildi"


def test_merge_lists_keeps_companies_missing_from_new_scrape():
    gone = _company("Gone", application_status=ApplicationStatus.APPLIED)
    kept = _company("Kept")
    merged = merge_company_lists([gone, kept], [_company("Kept"), _company("New")])
    assert {c.id for c in merged} == {gone.id, kept.id, f"{SOURCE}_new"}
    assert next(c for c in merged if c.id == gone.id).application_status == "applied"


# --- veritabanı ----------------------------------------------------------


def _row(db_path, cid):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        return dict(conn.execute("SELECT * FROM companies WHERE id = ?", (cid,)).fetchone())
    finally:
        conn.close()


def test_rescrape_does_not_reset_status_notes_or_found_contact(tmp_path):
    db = DatabaseManager(str(tmp_path / "t.db"))
    acme = _company("Acme", description="ilk açıklama", website="#")

    async def scenario():
        await db.init_db()
        await db.upsert_companies(_scraped(acme))
        # Betikler/arayüz: başvuru yapıldı, site ve e-posta bulundu.
        await db.update_fields(acme.id, {
            "application_status": "applied",
            "notes": "Kasım turu (CV ekli)",
            "website": "https://acme.com.tr",
            "contact_email": "ik@acme.com.tr",
        })
        # Yeniden scrape: kaynak bilgisi güncel, takip bilgisi yok.
        rescraped = _company("Acme", description="yeni açıklama", website="#")
        await db.upsert_companies(_scraped(rescraped, _company("Beta")))

    asyncio.run(scenario())

    row = _row(db.db_path, acme.id)
    assert row["application_status"] == "applied"
    assert row["notes"] == "Kasım turu (CV ekli)"
    assert row["website"] == "https://acme.com.tr"
    assert row["contact_email"] == "ik@acme.com.tr"
    assert row["description"] == "yeni açıklama"
    assert _row(db.db_path, f"{SOURCE}_beta")["application_status"] == "not_applied"


def test_rescrape_with_empty_description_keeps_old_description(tmp_path):
    db = DatabaseManager(str(tmp_path / "t.db"))

    async def scenario():
        await db.init_db()
        await db.upsert_companies(_scraped(_company("Acme", description="dolu")))
        await db.upsert_companies(_scraped(_company("Acme", description=None)))

    asyncio.run(scenario())
    assert _row(db.db_path, f"{SOURCE}_acme")["description"] == "dolu"


# --- JSON deposu ---------------------------------------------------------


def test_json_merge_preserves_tracking_and_dedupes(tmp_path):
    store = JsonStore(str(tmp_path))
    store.save_scraped_data(_scraped(
        _company("Acme", application_status=ApplicationStatus.APPLIED, notes="gönderildi",
                 contact_email="ik@acme.com.tr"),
        _company("Old Only", application_status=ApplicationStatus.INTERVIEW),
    ))

    store.merge_scraped_data(_scraped(
        _company("Acme", description="yeni"), _company("Acme", website="https://acme.io"),
    ))

    data = json.loads((tmp_path / f"{SOURCE}.json").read_text(encoding="utf-8"))
    by_id = {c["id"]: c for c in data["companies"]}
    assert len(data["companies"]) == data["total_companies"] == 2
    acme = by_id[f"{SOURCE}_acme"]
    assert acme["application_status"] == "applied"
    assert acme["notes"] == "gönderildi"
    assert acme["contact_email"] == "ik@acme.com.tr"
    assert acme["description"] == "yeni"
    assert acme["website"] == "https://acme.io"
    assert by_id[f"{SOURCE}_old_only"]["application_status"] == "interview"


def test_json_update_company_updates_every_duplicate_copy(tmp_path):
    store = JsonStore(str(tmp_path))
    store.save_scraped_data(_scraped(_company("Acme"), _company("Acme")))

    assert store.update_company(SOURCE, f"{SOURCE}_acme", {"application_status": "applied"})

    data = store.load_scraped_data(SOURCE)
    assert [c.application_status for c in data.companies] == ["applied", "applied"]
