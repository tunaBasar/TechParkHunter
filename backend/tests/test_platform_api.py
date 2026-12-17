import io
import json
import os
import sqlite3
import stat
import time
import zipfile

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.platform import applications as apps
from app.platform import local, notifications, portability, retention, scheduler
from app.platform import secrets as secrets_mod
from app.platform.db import set_db_path, default_db_path as auth_db


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("TPH_MASTER_KEY", "test-key")
    set_db_path(str(tmp_path / "t.db"))
    secrets_mod.reset_secret_store()
    from app.config import settings as cfg
    monkeypatch.setattr(cfg, "DATA_DIR", str(tmp_path))
    from app.platform.api import router
    app = FastAPI()
    local.install(app, set())
    app.include_router(router, prefix="/api")
    yield TestClient(app)
    set_db_path(None)
    secrets_mod.reset_secret_store()


def _login(c):
    return {}  # yerel masaüstü: giriş yok






def test_secrets_never_returned_or_exported(client):
    h = _login(client)
    client.put("/api/secrets/openai", json={"value": "SUPER-SECRET-VALUE"}, headers=h)
    listing = client.get("/api/secrets", headers=h)
    assert "SUPER-SECRET-VALUE" not in listing.text
    assert listing.json()[0]["name"] == "openai" and listing.json()[0]["set"] is True
    assert "SUPER-SECRET-VALUE" not in client.get("/api/settings", headers=h).text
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
    # Başka testlerin yüklediği modüller (Arama Profili, başvuran bilgileri...) bölüm kaydedebilir:
    # bu test yalnız kendi bölümüyle çalışsın, sonra eski kayıtlar geri gelsin.
    saved = dict(portability._sections)
    portability._sections.clear()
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
        portability._sections.update(saved)
    assert client.post("/api/import", files={"file": ("e.zip", b"x")}, headers=h).status_code == 400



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



def test_import_restores_jobs(client):
    from app.jobs.models import CREATE_JOBS_SQL
    from app.platform.db import connect
    h = _login(client)
    with connect() as c:
        c.execute(CREATE_JOBS_SQL)
        c.execute("INSERT INTO jobs (id, source, external_id, url, title, status) VALUES ('j1','s','e','u','Başlık','new')")
    z = client.get("/api/export", headers=h).content
    with connect() as c:
        c.execute("DELETE FROM jobs")
        c.execute("INSERT INTO jobs (id, source, external_id, url, title, status) VALUES ('j2','s','e2','u','Diğer','new')")
    r = client.post("/api/import", files={"file": ("e.zip", z)}, headers=h).json()
    assert r["jobs"] == 1
    assert client.post("/api/import", files={"file": ("e.zip", z)}, headers=h).json()["jobs"] == 0
    with connect() as c:
        assert {r[0] for r in c.execute("select id from jobs")} == {"j1", "j2"}


# --- Faz 5: bildirim, sürüm, geçmiş, yedek ----------------------------------------------

SA = {"type": "service_account", "project_id": "demo-proj", "private_key": "-----BEGIN PRIVATE KEY-----\nxx\n-----END PRIVATE KEY-----\n",
      "client_email": "x@demo-proj.iam.gserviceaccount.com"}


def test_notifications_and_removed_mobile_endpoints(client, monkeypatch):
    h = _login(client)
    # FCM/Android cihaz kaydı ve APK sürüm ucu 2026-12-16 kaldırıldı
    for method, url, body in (("post", "/api/push/devices", {"token": "t", "platform": "android"}),
                              ("delete", "/api/push/devices/t", None), ("put", "/api/push/fcm", SA),
                              ("delete", "/api/push/fcm", None), ("get", "/api/app/version", None)):
        r = getattr(client, method)(url, headers=h, **({"json": body} if body is not None else {}))
        assert r.status_code in (404, 405), (url, r.status_code)
    # Web Push ve VAPID yerel masaüstünde kaldırıldı; bildirim kutusu kalır.
    for url in ("/api/push/status", "/api/push/vapid-key"):
        assert client.get(url, headers=h).status_code == 404
    assert client.post("/api/push/subscribe", json={"endpoint": "https://x/y"}, headers=h).status_code == 404
    assert notifications.send_push("Başlık", "Gövde", "/ilan/j1") == 1
    n = client.get("/api/notifications", headers=h).json()
    assert len(n) == 1 and n[0]["url"] == "/ilan/j1" and n[0]["read_at"] is None
    assert client.get("/api/notifications", params={"since": n[0]["created_at"]}, headers=h).json() == []
    assert client.post("/api/notifications/read", json={"ids": [n[0]["id"]]}, headers=h).json() == {"updated": 1}
    assert client.get("/api/notifications", headers=h).json()[0]["read_at"]


def test_applications_packet_id_and_grouped(client):
    from app.apply import packets
    h = _login(client)
    packets.init()
    with auth_conn() as c:
        c.execute("INSERT INTO packets (id, job_id, status, company, title, created_at) VALUES ('p1','j1','ready','Acme A.Ş.','Backend','2026-01-01')")
    apps.insert_records([
        {"company": "Acme", "position": "Backend", "channel": "teknopark", "applied_at": "2026-01-02", "status": "gönderildi", "source_ref": "a:1"},
        {"company": "ACME Ltd.", "position": "Veri", "channel": "email", "applied_at": "2026-01-05", "status": "mülakat", "source_ref": "a:2"},
        {"company": "Diğer", "position": "X", "channel": "", "applied_at": "2026-01-03", "status": "applied", "source_ref": "a:3"}])
    rows = client.get("/api/applications", headers=h).json()
    assert len(rows) == 3 and {r["company"]: r["packet_id"] for r in rows}["Diğer"] is None
    assert all(r["packet_id"] == "p1" for r in rows if r["company"].lower().startswith("acme"))
    g = client.get("/api/applications?grouped=1", headers=h).json()
    acme = next(x for x in g if x["company"].lower().startswith("acme"))
    assert acme["count"] == 2 and sorted(acme["channels"]) == ["email", "teknopark"]
    assert acme["status"] == "mülakat" and acme["first_applied_at"] == "2026-01-02" and acme["last_applied_at"] == "2026-01-05"
    assert len(g) == 2 and len(acme["items"]) == 2


def auth_conn():
    from app.platform.db import connect
    return connect()


def test_backup_excludes_and_prunes(tmp_path):
    import tarfile
    from datetime import datetime
    from app.platform import backup
    data = tmp_path / "data"
    (data / "browser_profile").mkdir(parents=True)
    (data / "browser_profile" / "cookies").write_text("x")
    (data / "backups" / "auto").mkdir(parents=True)
    (data / "keep.txt").write_text("k")
    (data / "secret.key").write_text("sır", encoding="utf-8")
    db = tmp_path / "x.db"
    sqlite3.connect(db).executescript("create table t(a); insert into t values (1);")
    out = backup.make_backup(tmp_path / "out", str(db), data)
    names = tarfile.open(out / "data.tar.gz").getnames()
    assert "data/keep.txt" in names and not any("browser_profile" in n or "secret.key" in n or "backups" in n for n in names)
    assert sqlite3.connect(out / "techpark_hunter.db").execute("select a from t").fetchone() == (1,)
    root = tmp_path / "auto"
    for i in range(10):
        (root / f"2026-01-{i + 1:02d}").mkdir(parents=True)
    backup.prune(root, 7)
    assert len(list(root.iterdir())) == 7 and not (root / "2026-01-01").exists()


def test_app_variant_setting_ignored(client):
    h = _login(client)
    assert "app_variant" not in client.get("/api/settings", headers=h).json()
    assert client.put("/api/settings", json={"app_variant": "notify"}, headers=h).status_code == 200
    assert client.put("/api/settings", json={"app_variant": "x"}, headers=h).status_code == 200
    assert "app_variant" not in client.get("/api/settings", headers=h).json()


def test_daily_email_limit_user_settable_up_to_500(tmp_path):
    """Günlük mail sınırını kullanıcı belirler (0-500); aralık dışı ve sayı olmayan değer 400."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.platform import api as platform_api
    from app.platform.db import set_db_path

    set_db_path(str(tmp_path / "t.db"))
    try:
        app = FastAPI()
        app.include_router(platform_api.router, prefix="/api")
        c = TestClient(app)
        assert c.put("/api/settings", json={"daily_email_limit": 250}).json()["daily_email_limit"] == 250
        for bad in (501, -1, "50", 12.5, True):
            r = c.put("/api/settings", json={"daily_email_limit": bad})
            assert r.status_code == 400 and "Günlük mail sınırı" in r.json()["detail"], bad
        assert c.get("/api/settings").json()["daily_email_limit"] == 250
        assert c.put("/api/settings", json={"daily_invite_limit": 101}).status_code == 400
    finally:
        set_db_path(None)


def test_raising_daily_limit_resumes_approved_queue(tmp_path, monkeypatch):
    """Sınır artınca onaylı kuyruk hemen sürer; düşürünce ya da aynı kalınca tetiklenmez."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.outreach import sender
    from app.platform import api as platform_api
    from app.platform.db import set_db_path

    kicks = []
    monkeypatch.setattr(sender, "kick", lambda: kicks.append(1))
    set_db_path(str(tmp_path / "t.db"))
    try:
        app = FastAPI()
        app.include_router(platform_api.router, prefix="/api")
        c = TestClient(app)
        c.put("/api/settings", json={"daily_email_limit": 10})
        kicks.clear()
        c.put("/api/settings", json={"daily_email_limit": 10})
        c.put("/api/settings", json={"daily_email_limit": 5})
        c.put("/api/settings", json={"ai_eval_threshold": 90})
        assert kicks == []
        c.put("/api/settings", json={"daily_email_limit": 60})
        assert kicks == [1]
        assert c.put("/api/settings", json={"daily_email_limit": 999}).status_code == 400
        assert kicks == [1]
    finally:
        set_db_path(None)
