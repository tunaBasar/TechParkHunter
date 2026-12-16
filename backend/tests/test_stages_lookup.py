"""İlan arama (lookup) ve başvuru aşamaları."""

from __future__ import annotations

import pytest

from app.platform import applications as apps
from app.platform import tenancy
from tests.test_tenancy import _h, _two_users, app_client, multiuser  # noqa: F401

URL = "https://careers.example.com/jobs/123/?utm_source=x#top"


@pytest.mark.parametrize("status,stage", [
    ("gönderildi", "applied"), ("applied", "applied"), ("", "applied"), ("bilinmeyen şey", "applied"),
    ("cevap geldi", "replied"), ("replied", "replied"), ("yanıt geldi", "replied"),
    ("cevap yok", "applied"), ("mülakat", "interview"), ("Mülakat daveti", "interview"),
    ("interview", "interview"), ("teklif geldi", "offer"), ("offer", "offer"), ("accepted", "offer"),
    ("red", "rejected"), ("Reddedildi", "rejected"), ("rejected", "rejected"), ("olumsuz", "rejected"),
    ("withdrawn", "withdrawn"), ("geri çekildi", "withdrawn"), ("not_applied", "applied"),
    ("İPTAL", "withdrawn"),
])
def test_stage_mapping(status, stage):
    assert apps.derive_stage(status) == stage


def test_lookup_stage_and_isolation(app_client):
    c = app_client
    a, b = _two_users(c)
    ha, hb = _h(a["token"]), _h(b["token"])
    r = c.post("/api/jobs/manual", headers=ha, json={"url": URL, "text": "Backend Developer ilanı. " * 10,
                                                      "title": "Backend", "company": "Acme"})
    assert r.status_code in (200, 201), r.text
    jid = r.json()["id"]
    # normalize eşleşme (izleme parametresi ve eğik çizgi fark etmez)
    r = c.get("/api/jobs/lookup", params={"url": "https://careers.example.com/jobs/123"}, headers=ha)
    assert r.status_code == 200 and r.json() == {"job_id": jid}
    assert c.get("/api/jobs/lookup", params={"url": URL}, headers=ha).json() == {"job_id": jid}
    assert c.get("/api/jobs/lookup", params={"url": "https://x.example.com/none"}, headers=ha).json() == {"job_id": None}
    assert c.get("/api/jobs/lookup", params={"url": ""}, headers=ha).json() == {"job_id": None}
    assert c.get("/api/jobs/lookup", params={"url": URL}, headers=hb).json() == {"job_id": None}
    assert c.get("/api/jobs/lookup", params={"url": URL}).json() == {"job_id": jid}  # yerelde id 1

    # başvurular: iki kullanıcı
    with tenancy.use_user(a["user"]["id"]):
        apps.insert_records([
            {"company": "Acme", "position": "A", "applied_at": "2026-01-01", "status": "gönderildi", "source_ref": "t:1"},
            {"company": "Acme Ltd", "position": "B", "applied_at": "2026-01-02", "status": "red", "source_ref": "t:2"},
            {"company": "Acme", "position": "C", "applied_at": "2026-01-03", "status": "cevap geldi", "source_ref": "t:3"}])
    rows = c.get("/api/applications", headers=ha).json()
    assert {r["position"]: r["stage"] for r in rows} == {"A": "applied", "B": "rejected", "C": "replied"}
    assert "status" in rows[0] and "packet_id" in rows[0]
    g = c.get("/api/applications?grouped=1", headers=ha).json()
    assert len(g) == 1 and g[0]["stage"] == "replied" and g[0]["status"]
    by = {r["position"]: r["id"] for r in rows}

    # PATCH
    r = c.patch(f"/api/applications/{by['A']}", headers=ha, json={"stage": "interview", "note": "Salı 14:00"})
    assert r.status_code == 200 and r.json()["stage"] == "interview" and r.json()["stage_note"] == "Salı 14:00"
    assert r.json()["stage_changed_at"]
    assert c.get("/api/applications?grouped=1", headers=ha).json()[0]["stage"] == "interview"
    assert c.patch(f"/api/applications/{by['A']}", headers=ha, json={"stage": "offer"}).json()["stage_note"] == "Salı 14:00"
    assert c.patch(f"/api/applications/{by['A']}", headers=ha, json={"stage": "bogus"}).status_code == 400
    assert c.patch("/api/applications/99999", headers=ha, json={"stage": "offer"}).status_code == 404
    # B, A'nın kaydına dokunamaz ve görmez
    assert c.patch(f"/api/applications/{by['A']}", headers=hb, json={"stage": "withdrawn"}).status_code == 404
    assert c.get("/api/applications", headers=hb).json() == []
    assert c.get("/api/applications", headers=ha).json()[-1]["stage"] in apps.STAGES
    stages = {r["position"]: r["stage"] for r in c.get("/api/applications", headers=ha).json()}
    assert stages["A"] == "offer"


def test_stage_columns_idempotent_alter(tmp_path):
    import sqlite3

    db = str(tmp_path / "old.db")
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE applications (id INTEGER PRIMARY KEY AUTOINCREMENT, company TEXT NOT NULL, position TEXT DEFAULT '', "
                "channel TEXT DEFAULT '', location TEXT DEFAULT '', applied_at TEXT DEFAULT '', status TEXT DEFAULT '', "
                "notes TEXT DEFAULT '', source_ref TEXT DEFAULT '', cv_path TEXT DEFAULT '')")
    con.execute("INSERT INTO applications (company, status) VALUES ('X', 'mülakat')")
    con.commit(); con.close()
    apps.init(db); apps.init(db)
    assert apps.list_applications(db)[0]["stage"] == "interview"
