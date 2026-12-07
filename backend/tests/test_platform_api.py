import io
import json
import os
import sqlite3
import time
import zipfile

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.platform import applications as apps
from app.platform import auth, portability, push, retention, scheduler
from app.platform import secrets as secrets_mod
from app.platform.db import set_db_path, default_db_path as auth_db


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("TPH_MASTER_KEY", "test-key")
    set_db_path(str(tmp_path / "t.db"))
    secrets_mod.reset_secret_store()
    auth.reset_rate_limit()
    from app.platform.api import router
    app = FastAPI()
    auth.install_auth(app)
    app.include_router(auth.router, prefix="/api/auth")
    app.include_router(router, prefix="/api")
    yield TestClient(app)
    set_db_path(None)
    secrets_mod.reset_secret_store()


def _login(c):
    t = c.post("/api/auth/setup", json={"password": "gizli-parola"}).json()["token"]
    return {"Authorization": f"Bearer {t}"}


def test_protected_returns_401(client):
    for path in ["/api/settings", "/api/secrets", "/api/export", "/api/applications", "/api/push/vapid-key"]:
        assert client.get(path).status_code == 401
    assert client.get("/api/settings", headers={"Authorization": "Bearer yanlis"}).status_code == 401
    assert client.get("/api/auth/status").json() == {"initialized": False}


def test_auth_flow(client):
    h = _login(client)
    assert client.get("/api/settings", headers=h).status_code == 200
    assert client.post("/api/auth/setup", json={"password": "baska-parola"}).status_code == 409
    assert client.post("/api/auth/login", json={"password": "yanlis"}).status_code == 401
    t2 = client.post("/api/auth/login", json={"password": "gizli-parola"}).json()["token"]
    h2 = {"Authorization": f"Bearer {t2}"}
    client.post("/api/auth/logout", headers=h2)
    assert client.get("/api/settings", headers=h2).status_code == 401
    # token düz metin saklanmaz
    rows = sqlite3.connect(auth_db()).execute("select token_hash from auth_tokens").fetchall()
    assert all(h["Authorization"][7:] not in r[0] for r in rows)


def test_rate_limit(client):
    _login(client)
    codes = [client.post("/api/auth/login", json={"password": "x"}).status_code for _ in range(7)]
    assert codes[:5] == [401] * 5 and codes[5] == 429
    assert client.post("/api/auth/login", json={"password": "gizli-parola"}).status_code == 429


def test_auth_not_required_flag(tmp_path):
    set_db_path(str(tmp_path / "t.db"))
    app = FastAPI()
    auth.install_auth(app, required=lambda: False)

    @app.get("/api/x")
    def x():
        return 1
    assert TestClient(app).get("/api/x").status_code == 200
    set_db_path(None)


def test_secrets_never_returned_or_exported(client):
    h = _login(client)
    client.put("/api/secrets/openai", json={"value": "SUPER-SECRET-VALUE"}, headers=h)
    listing = client.get("/api/secrets", headers=h)
    assert "SUPER-SECRET-VALUE" not in listing.text
    assert listing.json()[0]["name"] == "openai" and listing.json()[0]["set"] is True
    assert "SUPER-SECRET-VALUE" not in client.get("/api/settings", headers=h).text
    client.get("/api/push/vapid-key", headers=h)  # VAPID özel anahtarı kasada
    client.put("/api/settings", json={"daily_email_limit": 3}, headers=h)
    z = client.get("/api/export", headers=h).content
    zf = zipfile.ZipFile(io.BytesIO(z))
    blob = b"".join(zf.read(n) for n in zf.namelist())
    assert b"SUPER-SECRET-VALUE" not in blob and b"BEGIN PRIVATE" not in blob
    assert json.loads(zf.read("settings.json"))["daily_email_limit"] == 3
    assert "secrets" not in "".join(zf.namelist())
    assert client.put("/api/settings", json={"foo": 1}, headers=h).status_code == 400


def test_export_import_roundtrip(client):
    h = _login(client)
    apps.insert_records([{"company": "Acme", "position": "Dev", "source_ref": "k:1"}])
    portability.register_section("profile", lambda: {"prompt.txt": b"merhaba"},
                                 lambda files: len(files))
    try:
        z = client.get("/api/export", headers=h).content
        assert b"merhaba" in b"".join(zipfile.ZipFile(io.BytesIO(z)).read(n) for n in ["profile/prompt.txt"])
        r = client.post("/api/import", files={"file": ("e.zip", z)}, headers=h)
        assert r.status_code == 200 and r.json()["sections"] == {"profile": 1}
        assert r.json()["applications"] == 0  # tekrar eklenmez
    finally:
        portability._sections.clear()
    assert client.post("/api/import", files={"file": ("e.zip", b"x")}, headers=h).status_code == 400


def test_push(client, monkeypatch):
    h = _login(client)
    key = client.get("/api/push/vapid-key", headers=h).json()["key"]
    assert len(key) > 60
    assert client.get("/api/push/vapid-key", headers=h).json()["key"] == key
    client.post("/api/push/subscribe", json={"endpoint": "https://e/1", "keys": {}}, headers=h)
    calls = []
    monkeypatch.setattr(push, "_webpush", lambda **kw: calls.append(kw))
    assert push.send_push("Başlık", "Gövde", "/x") == 1
    assert json.loads(calls[0]["data"])["url"] == "/x"


def test_scheduler_times_and_interval():
    import asyncio
    asyncio.run(_sched())


async def _sched():
    from datetime import datetime
    scheduler._jobs.clear()
    ran = []

    async def f():
        ran.append(1)
    scheduler.register_job("t", f, times=lambda: ["08:30"])
    scheduler.register_job("i", f, interval=10)
    t = datetime(2026, 1, 1, 8, 30)
    assert await scheduler.run_due(t, mono=time.monotonic()) == ["t"]
    assert await scheduler.run_due(t, mono=time.monotonic()) == []
    assert await scheduler.run_due(datetime(2026, 1, 1, 9, 0), mono=time.monotonic() + 11) == ["i"]
    scheduler._jobs.clear()


def test_retention(tmp_path):
    retention.clear_hooks()
    old, new, sent = (tmp_path / "a" / "old.pdf"), (tmp_path / "b" / "new.pdf"), (tmp_path / "c" / "sent.pdf")
    for p in (old, new, sent):
        p.parent.mkdir()
        p.write_bytes(b"%PDF")
    past = time.time() - 40 * 86400
    os.utime(old, (past, past))
    os.utime(sent, (past, past))
    retention.register_sent_hook(lambda p: p.name == "sent.pdf")
    removed = retention.cleanup_cvs(30, base=tmp_path)
    retention.clear_hooks()
    assert removed == [str(old)] and new.exists() and sent.exists()


def test_parsers(tmp_path):
    t = "| Şirket | Durum |\n|---|---|\n| Acme | Başvuruldu |\n| Beta | Red |\n"
    assert [r["company"] for r in apps.parse_company_status_table(t)] == ["Acme", "Beta"]
    k = ("| Tarih | Şirket | Pozisyon | Yer | ATS | Gönderilen CV | Durum |\n|--|--|--|--|--|--|--|\n"
         "| 2026-01-02 | Acme | Backend | Ankara | Lever | cv.pdf | Bekliyor |\n")
    r = apps.parse_basvuru_kaydi(k)[0]
    assert (r["company"], r["position"], r["channel"], r["cv_path"]) == ("Acme", "Backend", "Lever", "cv.pdf")
    db = tmp_path / "tp.db"
    c = sqlite3.connect(db)
    c.execute("create table companies (id text, name text, source_name text, application_status text, notes text, updated_at text)")
    c.execute("insert into companies values ('a','Acme','Park','applied','n','2026-01-01T00:00')")
    c.execute("insert into companies values ('b','Beta','Park','not_applied','','')")
    c.commit(); c.close()
    assert [x["company"] for x in apps.parse_teknopark_db(str(db))] == ["Acme"]
    ob = json.dumps([{"id": "x", "name": "Acme", "to": "a@b.c", "sent_at": "2026-01-01T10:00"},
                     {"id": "y", "name": "Beta", "to": "b@b.c", "sent_at": None}])
    assert [x["company"] for x in apps.parse_outbox_json(ob)] == ["Acme"]


def test_insert_dedupe(tmp_path):
    db = str(tmp_path / "a.db")
    recs = apps.parse_company_status_table("| Şirket | Durum |\n|--|--|\n| Acme | x |\n")
    assert apps.insert_records(recs, db) == 1
    assert apps.insert_records(recs, db) == 0


def test_main_app_protected_without_token():
    from app.main import app
    c = TestClient(app)  # lifespan çalıştırılmaz
    assert c.get("/api/jobs").status_code == 401
    assert c.get("/health").status_code == 200
