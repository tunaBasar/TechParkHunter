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
from app.platform import auth, portability, push, retention, scheduler
from app.platform import secrets as secrets_mod
from app.platform.db import set_db_path, default_db_path as auth_db


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("TPH_MASTER_KEY", "test-key")
    set_db_path(str(tmp_path / "t.db"))
    secrets_mod.reset_secret_store()
    from app.config import settings as cfg
    monkeypatch.setattr(cfg, "DATA_DIR", str(tmp_path))
    monkeypatch.setenv("TPH_SETUP_CODE", "KOD123")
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
    t = c.post("/api/auth/setup", json={"password": "gizli-parola", "setup_code": "KOD123"}).json()["token"]
    return {"Authorization": f"Bearer {t}"}


def test_protected_returns_401(client):
    for path in ["/api/settings", "/api/secrets", "/api/export", "/api/applications", "/api/push/vapid-key"]:
        assert client.get(path).status_code == 401
    assert client.get("/api/settings", headers={"Authorization": "Bearer yanlis"}).status_code == 401
    assert client.get("/api/auth/status").json() == {"initialized": False, "setup_code_required": True,
                                                      "registration": "invite"}


def test_auth_flow(client):
    h = _login(client)
    assert client.get("/api/settings", headers=h).status_code == 200
    assert client.post("/api/auth/setup", json={"password": "baska-parola", "setup_code": "KOD123"}).status_code == 409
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


def test_setup_requires_code(client, tmp_path, monkeypatch):
    r = client.post("/api/auth/setup", json={"password": "gizli-parola"})
    assert r.status_code == 403
    assert client.post("/api/auth/setup", json={"password": "gizli-parola", "setup_code": "yanlis"}).status_code == 403
    assert client.get("/api/auth/status").json()["initialized"] is False


def test_generated_setup_code_file(client, tmp_path, monkeypatch):
    monkeypatch.delenv("TPH_SETUP_CODE")
    assert client.get("/api/auth/status").json()["setup_code_required"] is True
    f = tmp_path / "setup_code.txt"
    assert f.exists() and stat.S_IMODE(os.stat(f).st_mode) == 0o600
    code = f.read_text().strip()
    r = client.post("/api/auth/setup", json={"password": "gizli-parola", "setup_code": code})
    assert r.status_code == 200
    assert not f.exists()


def test_forwarded_for_rate_limit(client, monkeypatch):
    from app.config import settings as cfg
    _login(client)
    # güvenilmeyen eşten gelen XFF yok sayılır: herkes tek IP
    for i in range(5):
        client.post("/api/auth/login", json={"password": "x"}, headers={"X-Forwarded-For": f"9.9.9.{i}"})
    assert client.post("/api/auth/login", json={"password": "x"}, headers={"X-Forwarded-For": "9.9.9.99"}).status_code == 429
    auth.reset_rate_limit()
    monkeypatch.setattr(cfg, "TRUSTED_PROXIES", "testclient,127.0.0.1")
    monkeypatch.setattr(auth, "_trusted", lambda ip: True)
    for _ in range(5):
        client.post("/api/auth/login", json={"password": "x"}, headers={"X-Forwarded-For": "1.1.1.1, 10.0.0.1"})
    assert client.post("/api/auth/login", json={"password": "x"}, headers={"X-Forwarded-For": "1.1.1.1"}).status_code == 429
    # farklı istemci IP'si etkilenmez
    assert client.post("/api/auth/login", json={"password": "gizli-parola"}, headers={"X-Forwarded-For": "2.2.2.2"}).status_code == 200


def test_trusted_proxy_cidr(monkeypatch):
    from app.config import settings as cfg
    monkeypatch.setattr(cfg, "TRUSTED_PROXIES", "127.0.0.1,172.16.0.0/12")
    assert auth._trusted("172.18.0.3") and auth._trusted("127.0.0.1")
    assert not auth._trusted("8.8.8.8")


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


def test_push_devices_fcm_and_notifications(client, monkeypatch):
    import httpx
    h = _login(client)
    assert client.post("/api/push/devices", json={"token": "tok-a", "platform": "android", "app_version": "1.0"}, headers=h).status_code == 200
    client.post("/api/push/devices", json={"token": "tok-b", "platform": "android"}, headers=h)
    assert client.post("/api/push/devices", json={"token": "t", "platform": "web"}, headers=h).status_code == 422
    st = client.get("/api/push/status", headers=h).json()
    assert st["fcm_configured"] is False and len(st["devices"]) == 2 and "token" not in st["devices"][0]
    # geçersiz hizmet hesabı
    assert client.put("/api/push/fcm", json={"type": "x"}, headers=h).status_code == 400
    r = client.put("/api/push/fcm", json=SA, headers=h)
    assert r.status_code == 200 and "private_key" not in r.text
    st = client.get("/api/push/status", headers=h).json()
    assert st["fcm_configured"] and st["fcm_project_id"] == "demo-proj" and "private_key" not in json.dumps(st)

    calls = []

    def handler(req: httpx.Request):
        body = json.loads(req.content)["message"]
        calls.append((str(req.url), req.headers["authorization"], body))
        if body["token"] == "tok-b":
            return httpx.Response(404, json={"error": {"status": "NOT_FOUND", "details": [{"errorCode": "UNREGISTERED"}]}})
        return httpx.Response(200, json={"name": "ok"})

    monkeypatch.setattr(push, "_http_client", lambda: httpx.Client(transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(push, "_fcm_access_token", lambda info: "AT")
    # Web Push bozuk olsa da FCM çalışır
    monkeypatch.setattr(push, "_webpush", lambda **kw: (_ for _ in ()).throw(RuntimeError("bozuk")))
    push.save_subscription({"endpoint": "https://x/y", "keys": {}})
    sent = push.send_push("Başlık", "Gövde", "/ilan/j1")
    assert sent == 1
    assert calls[0][0] == "https://fcm.googleapis.com/v1/projects/demo-proj/messages:send"
    assert calls[0][1] == "Bearer AT"
    assert calls[0][2]["android"]["priority"] == "high" and calls[0][2]["data"]["url"] == "/ilan/j1"
    assert [d["platform"] for d in push.list_devices()] == ["android"]  # tok-b silindi
    # bildirim kutusu
    n = client.get("/api/notifications", headers=h).json()
    assert len(n) == 1 and n[0]["url"] == "/ilan/j1" and n[0]["read_at"] is None
    assert client.get("/api/notifications", params={"since": n[0]["created_at"]}, headers=h).json() == []
    assert client.post("/api/notifications/read", json={"ids": [n[0]["id"]]}, headers=h).json() == {"updated": 1}
    assert client.get("/api/notifications", headers=h).json()[0]["read_at"]
    # FCM yokken hata yok
    assert client.delete("/api/push/fcm", headers=h).status_code == 200
    calls.clear()
    push.send_push("b", "c")
    assert calls == [] and len(push.list_notifications()) == 2
    assert client.delete("/api/push/devices/tok-a", headers=h).status_code == 200
    assert client.get("/api/push/status", headers=h).json()["devices"] == []


def test_app_version(client, tmp_path, monkeypatch):
    from app.config import settings as cfg
    h = _login(client)
    apk = tmp_path / "apk"
    monkeypatch.setattr(cfg, "APK_DIR", str(apk))
    assert client.get("/api/app/version").status_code == 401
    assert client.get("/api/app/version", headers=h).json() == {"version": None}
    apk.mkdir()
    (apk / "latest.json").write_text(json.dumps({"version": "1.2.0", "apk_url": "/indir/techparkhunter-1.2.0.apk",
                                                  "notes": "Yenilikler", "published_at": "2026-12-08T00:00:00+00:00"}))
    d = client.get("/api/app/version", headers=h).json()
    assert d["version"] == "1.2.0" and d["apk_url"].endswith("1.2.0.apk") and d["notes"] == "Yenilikler"
    # göreli -> mutlak (genel adres yoksa istek başlıklarından)
    assert d["apk_url"].startswith("http") and d["apk_url"].endswith("/indir/techparkhunter-1.2.0.apk")
    d2 = client.get("/api/app/version", headers={**h, "X-Forwarded-Proto": "https", "X-Forwarded-Host": "a.example"}).json()
    assert d2["apk_url"] == "https://a.example/indir/techparkhunter-1.2.0.apk"
    monkeypatch.setattr(cfg, "MCP_PUBLIC_URL", "https://pub.example/")
    assert client.get("/api/app/version", headers=h).json()["apk_url"] == "https://pub.example/indir/techparkhunter-1.2.0.apk"
    # zaten mutlaksa dokunma
    (apk / "latest.json").write_text(json.dumps({"version": "1.2.0", "apk_url": "https://cdn.example/x.apk"}))
    assert client.get("/api/app/version", headers=h).json()["apk_url"] == "https://cdn.example/x.apk"


def test_basvuru_kaydi_channel_and_fix(client):
    text = """| Tarih | Şirket | Pozisyon | Yer | ATS | Gönderilen CV | Durum |
|---|---|---|---|---|---|---|
| 2026-11-13 | CTG Bilişim | Junior Dev | Ankara | 79 | CV.pdf | Gönderildi (LinkedIn Kolay Başvuru) |
| 2026-11-16 | M3 USA | AI Eng | ABD | 94 | CV_M3.pdf | Form 5/7 adımda |
"""
    recs = apps.parse_basvuru_kaydi(text)
    assert [r["channel"] for r in recs] == ["linkedin", ""] and recs[0]["notes"] == "ATS: 79"
    # eski hatalı satır
    old = [dict(r, channel=str(a)) for r, a in zip(recs, (79, 94))]
    for o in old:
        o["notes"] = ""
    apps.insert_records(old)
    from scripts.fix_basvuru_kaydi import fix
    assert len(fix(recs, apply=False)) == 2
    assert {r["channel"] for r in apps.list_applications()} == {"79", "94"}
    assert len(fix(recs, apply=True)) == 2
    assert fix(recs, apply=True) == []
    assert sorted(r["channel"] for r in apps.list_applications()) == ["", "linkedin"]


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
    (data / "secret.key").write_text("sır")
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


def test_fcm_invalid_argument_only_deletes_on_token_violation(client, monkeypatch):
    import httpx
    from app.platform import secrets as sm
    sm.get_secret_store().set(push.FCM_SECRET, json.dumps(SA))
    push.save_device("bad-tok", "android")
    push.save_device("ok-tok", "android")
    mode = {"v": "payload"}

    def handler(req):
        tok = json.loads(req.content)["message"]["token"]
        if mode["v"] == "payload":
            return httpx.Response(400, json={"error": {"status": "INVALID_ARGUMENT", "details": [
                {"fieldViolations": [{"field": "message.data"}]}]}})
        if tok == "bad-tok":
            return httpx.Response(400, json={"error": {"status": "INVALID_ARGUMENT", "details": [
                {"fieldViolations": [{"field": "message.token"}]}]}})
        return httpx.Response(200, json={})

    monkeypatch.setattr(push, "_http_client", lambda: httpx.Client(transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(push, "_fcm_access_token", lambda info: "AT")
    push.send_push("a", "b")
    assert len(push.list_devices()) == 2  # bozuk yük: kimse silinmez
    mode["v"] = "token"
    push.send_push("a", "b")
    assert len(push.list_devices()) == 1


def test_app_version_apk_url_notify(client, tmp_path, monkeypatch):
    from app.config import settings as cfg
    h = _login(client)
    apk = tmp_path / "apk"
    apk.mkdir()
    monkeypatch.setattr(cfg, "APK_DIR", str(apk))
    monkeypatch.setattr(cfg, "MCP_PUBLIC_URL", "https://pub.example")
    f = apk / "latest.json"
    f.write_text(json.dumps({"version": "1.2.0", "apk_url": "/indir/techparkhunter-1.2.0.apk"}))
    assert client.get("/api/app/version", headers=h).json()["apk_url_notify"] is None
    f.write_text(json.dumps({"version": "1.2.0", "apk_url": "/indir/a.apk", "apk_url_notify": "/indir/bildirimli-1.2.0.apk"}))
    d = client.get("/api/app/version", headers=h).json()
    assert d["apk_url_notify"] == "https://pub.example/indir/bildirimli-1.2.0.apk"
    assert d["apk_url"] == "https://pub.example/indir/a.apk"
    f.write_text(json.dumps({"version": "1.2.0", "apk_url": "/indir/a.apk", "apk_url_notify": "https://cdn.example/n.apk"}))
    assert client.get("/api/app/version", headers=h).json()["apk_url_notify"] == "https://cdn.example/n.apk"


def test_app_variant_setting_and_version(client, tmp_path, monkeypatch):
    from app.config import settings as cfg
    h = _login(client)
    apk = tmp_path / "apk"
    apk.mkdir()
    monkeypatch.setattr(cfg, "APK_DIR", str(apk))
    monkeypatch.setattr(cfg, "MCP_PUBLIC_URL", "https://pub.example")
    assert client.get("/api/settings", headers=h).json()["app_variant"] == "standard"
    assert client.put("/api/settings", json={"app_variant": "x"}, headers=h).status_code == 400
    f = apk / "latest.json"
    # eski biçim bozulmaz
    f.write_text(json.dumps({"version": "1.4.2", "apk_url": "/indir/a.apk", "notes": "s"}))
    client.put("/api/settings", json={"app_variant": "notify"}, headers=h)
    d = client.get("/api/app/version", headers=h).json()
    assert d["version"] == "1.4.2" and d["variant"] == "standard" and d["apk_url_notify"] is None
    f.write_text(json.dumps({"version": "1.4.2", "apk_url": "/indir/a.apk", "notes": "s", "apk_url_notify": "/indir/old.apk"}))
    assert client.get("/api/app/version", headers=h).json()["apk_url_notify"] == "https://pub.example/indir/old.apk"
    # notify bloğu
    f.write_text(json.dumps({"version": "1.4.2", "apk_url": "/indir/a.apk", "notes": "s",
                             "notify": {"version": "1.4.3", "apk_url": "/indir/bildirimli-1.4.3.apk", "notes": "n"}}))
    d = client.get("/api/app/version", headers=h).json()  # ayar notify
    assert (d["version"], d["notes"], d["variant"]) == ("1.4.3", "n", "notify")
    assert d["apk_url"] == d["apk_url_notify"] == "https://pub.example/indir/bildirimli-1.4.3.apk"
    # sorgu parametresi ayarı ezer
    d = client.get("/api/app/version?variant=standard", headers=h).json()
    assert d["version"] == "1.4.2" and d["variant"] == "standard" and d["apk_url_notify"].endswith("bildirimli-1.4.3.apk")
    client.put("/api/settings", json={"app_variant": "standard"}, headers=h)
    assert client.get("/api/app/version", headers=h).json()["version"] == "1.4.2"
    assert client.get("/api/app/version?variant=notify", headers=h).json()["version"] == "1.4.3"
    assert client.get("/api/app/version?variant=zzz", headers=h).status_code == 400
