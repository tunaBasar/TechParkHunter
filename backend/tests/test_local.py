"""Yerel masaüstü: veri dizini, port, statik arayüz, kalıcı zamanlayıcı, taşıma (zip ve sunucu yedeği).
Sahte kişi: Deniz Yılmaz, deniz@example.com."""

from __future__ import annotations

import asyncio
import io
import socket
import sqlite3
from contextlib import closing
import sys
import tarfile
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.platform import scheduler, tenancy
from app.platform import db as platform_db
from app.platform import secrets as secrets_mod


def _setraw(monkeypatch, name, value):
    from app.config import settings

    with tenancy.use_legacy():
        monkeypatch.setattr(settings, name, value)


@pytest.fixture
def local_root(tmp_path, monkeypatch):
    root = tmp_path / "a"
    root.mkdir()
    _setraw(monkeypatch, "DATA_DIR", str(root))
    _setraw(monkeypatch, "WEB_DIST", str(tmp_path / "dist"))
    monkeypatch.setenv("TPH_MASTER_KEY", "yerel-test-anahtari")
    platform_db.set_db_path(None)
    secrets_mod.reset_secret_store()

    def no_net(*a, **k):
        raise OSError("testte ağ yok")

    import app.jobs.sources as src
    monkeypatch.setattr(src, "_fetch", no_net)
    tok = tenancy.set_current(None)
    yield root
    tenancy.reset(tok)
    secrets_mod.reset_secret_store()


# --- veri dizini ve port ------------------------------------------------------------------

@pytest.mark.parametrize("plat,expect", [("linux", "techparkhunter"), ("darwin", "TechParkHunter"),
                                         ("win32", "TechParkHunter")])
def test_default_data_dir_per_os(monkeypatch, plat, expect):
    from app import config

    monkeypatch.setattr(sys, "platform", plat)
    seen = {}

    def fake(name, appauthor=None, roaming=False):
        seen.update(name=name, roaming=roaming)
        return f"/x/{name}"
    import platformdirs
    monkeypatch.setattr(platformdirs, "user_data_dir", fake)
    assert config.default_data_dir() == f"/x/{expect}"
    assert seen["roaming"] is True  # Windows: %APPDATA% (Roaming)


def test_linux_default_is_xdg_data_home(monkeypatch, tmp_path):
    from app import config

    if not sys.platform.startswith("linux"):
        pytest.skip("yalnız Linux")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "share"))
    assert config.default_data_dir() == str(tmp_path / "share" / "techparkhunter")


def test_env_data_dir_wins(monkeypatch, tmp_path):
    from app.config import Settings

    monkeypatch.setenv("DATA_DIR", str(tmp_path / "ozel"))
    s = Settings(_env_file=None)
    assert object.__getattribute__(s, "__dict__")["DATA_DIR"] == str(tmp_path / "ozel")
    assert object.__getattribute__(s, "__dict__")["HOST"] == "127.0.0.1"


def test_pick_port_skips_busy():
    from app import serve

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen(1)
        busy = s.getsockname()[1]
        p = serve.pick_port("127.0.0.1", busy)
        assert p != busy and p > busy


def test_runtime_file(local_root):
    from app import serve

    p = serve.write_runtime("127.0.0.1", 8799)
    assert p == local_root / "server.json"
    assert '"url": "http://127.0.0.1:8799"' in p.read_text()


# --- statik arayüz ----------------------------------------------------------------------

def test_static_spa_and_api_separation(local_root, tmp_path):
    from app.main import app

    dist = tmp_path / "dist"
    (dist / "_expo" / "static" / "js").mkdir(parents=True)
    (dist / "index.html").write_text("<html>SPA</html>")
    (dist / "_expo" / "static" / "js" / "app.js").write_text("console.log(1)")
    (tmp_path / "gizli.txt").write_text("disari")
    with TestClient(app) as c:
        assert c.get("/").text == "<html>SPA</html>"
        r = c.get("/_expo/static/js/app.js")
        assert r.text == "console.log(1)" and "immutable" in r.headers["cache-control"]
        assert c.get("/bugun").text == "<html>SPA</html>"          # SPA geri düşüşü
        assert c.get("/ilan/abc/detay").text == "<html>SPA</html>"
        r = c.get("/api/yok-boyle-uc")
        assert r.status_code == 404 and r.headers["content-type"].startswith("application/json")
        assert c.get("/api/settings").status_code == 200
        assert c.get("/health").json()["app"] == "techparkhunter"
        assert "disari" not in c.get("/..%2Fgizli.txt").text
        assert "disari" not in c.get("/%2e%2e/gizli.txt").text


def test_root_without_dist_explains(local_root):
    from app.main import app

    with TestClient(app) as c:
        assert "expo export" in c.get("/").json()["web"]


def test_no_extension_download_or_fill_endpoints(local_root, tmp_path):
    """Eklenti ve doldurma motoru kaldırıldı: indirme sayfası SPA'ya düşer, doldurma uçları yok."""
    from app.main import app

    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<html>SPA</html>")
    with TestClient(app) as c:
        assert c.get("/indir/eklenti.html").text == "<html>SPA</html>"
        assert c.get("/indir/eklenti.zip").text == "<html>SPA</html>"
        for method, path in [("GET", "/api/fill/profile"), ("GET", "/api/fill/saved-answers"),
                             ("POST", "/api/fill/answers"), ("GET", "/api/jobs/j1/fill-context"),
                             ("POST", "/api/applications/observed"), ("POST", "/api/jobs/save-url")]:
            assert c.request(method, path, json={}).status_code in (404, 405), path
        paths = app.openapi()["paths"]
        assert not [p for p in paths if "/fill" in p or p.endswith("/observed") or p.endswith("/save-url")]


# --- kalıcı zamanlayıcı ---------------------------------------------------------------

def test_interval_job_resumes_after_restart(local_root):
    async def go():
        from app.platform import local
        await local.ensure_local_user(seed=False)
        with tenancy.use_user(1):
            scheduler.init_state()
        hits = []

        async def job():
            hits.append(1)
        old = dict(scheduler._jobs)
        scheduler._jobs.clear()
        try:
            t0 = datetime(2026, 12, 16, 10, 0)
            scheduler.register_job("gonder", job, interval=600)
            assert await scheduler.run_due(now=t0) == ["gonder"]          # ilk açılış: hemen
            assert await scheduler.run_due(now=t0 + timedelta(minutes=5)) == []
            # uygulama kapandı, yeniden açıldı (kayıt yenilenir): son çalışmadan devam
            scheduler.register_job("gonder", job, interval=600)
            assert await scheduler.run_due(now=t0 + timedelta(minutes=7)) == []
            assert await scheduler.run_due(now=t0 + timedelta(minutes=11)) == ["gonder"]
        finally:
            scheduler._jobs.clear()
            scheduler._jobs.update(old)
        assert len(hits) == 2

    asyncio.run(go())


def test_times_job_catches_up_missed_slot_once(local_root):
    async def go():
        from app.platform import local
        await local.ensure_local_user(seed=False)
        hits = []

        async def job():
            hits.append(1)
        old = dict(scheduler._jobs)
        scheduler._jobs.clear()
        try:
            with tenancy.use_user(1):
                scheduler.set_last_run("yedek", datetime(2026, 12, 15, 4, 0))
            scheduler.register_job("yedek", job, times=["04:00"], catch_up=True)
            # 04:00'te kapalıydı, 09:00'da açıldı: bir kez yetişir
            assert await scheduler.run_due(now=datetime(2026, 12, 16, 9, 0)) == ["yedek"]
            assert await scheduler.run_due(now=datetime(2026, 12, 16, 9, 1)) == []
            scheduler.register_job("yedek", job, times=["04:00"], catch_up=True)
            assert await scheduler.run_due(now=datetime(2026, 12, 16, 9, 2)) == []  # bugün zaten çalıştı
        finally:
            scheduler._jobs.clear()
            scheduler._jobs.update(old)
        assert hits == [1]

    asyncio.run(go())


def test_scheduled_search_catches_up_only_after_previous_run(local_root, monkeypatch):
    from datetime import timezone

    from app.search import runs

    async def go():
        from app.platform import local
        await local.ensure_local_user(seed=False)
    asyncio.run(go())
    started = []
    monkeypatch.setattr(runs, "start", lambda trigger: started.append(trigger) or {"id": "r"})
    monkeypatch.setattr(runs, "_schedule_keys", {})
    from app.platform.settings import set_setting
    with tenancy.use_user(1):
        set_setting(runs.SCHEDULE_KEY, {"enabled": True, "times": ["09:00"]})
        noon = datetime(2026, 12, 16, 12, 0, tzinfo=runs.TZ).astimezone(timezone.utc)
        assert asyncio.run(runs.scheduled_tick(noon)) is None  # hiç çalışmamış: kendiliğinden başlamaz
        scheduler.set_last_run(runs.SCHEDULE_RUN_STATE, datetime(2026, 12, 15, 9, 0, tzinfo=runs.TZ))
        assert asyncio.run(runs.scheduled_tick(noon)) == {"id": "r"}  # dünkünden sonra 09:00 kaçtı
        assert asyncio.run(runs.scheduled_tick(noon + timedelta(minutes=1))) is None
    assert started == ["schedule"]


# --- taşıma: /api/export -> /api/import (iki ayrı yerel kurulum) ---------------------------

def test_export_import_roundtrip_between_installs(local_root, tmp_path, monkeypatch):
    from app.main import app
    from app.platform import applications as apps

    with TestClient(app) as c:
        assert c.put("/api/applicant", json={"values": {"first_name": "Deniz", "last_name": "Yılmaz",
                                                        "email": "deniz@example.com"}}).status_code == 200
        c.put("/api/settings", json={"daily_email_limit": 7})
        c.put("/api/secrets/openai", json={"value": "SAHTE-GIZLI-DEGER"})
        with tenancy.use_user(1):
            from app.knowledge import store as kstore
            kstore.add_document("hayat.md", "Deniz Yılmaz, Python geliştirici.".encode())
            apps.insert_records([{"company": "Acme", "position": "Backend", "source_ref": "t:1"}])
        z = c.get("/api/export").content
    assert b"SAHTE-GIZLI-DEGER" not in b"".join(zipfile.ZipFile(io.BytesIO(z)).read(n)
                                                 for n in zipfile.ZipFile(io.BytesIO(z)).namelist())

    other = tmp_path / "b"
    other.mkdir()
    _setraw(monkeypatch, "DATA_DIR", str(other))
    secrets_mod.reset_secret_store()
    with TestClient(app) as c:
        r = c.post("/api/import", files={"file": ("e.zip", z)})
        assert r.status_code == 200, r.text
        s = r.json()
        assert s["applications"] == 1 and s["sections"].get("hayat_belgesi", 0) >= 1
        assert c.get("/api/applicant").json()["values"]["first_name"] == "Deniz"
        assert c.get("/api/settings").json()["daily_email_limit"] == 7
        assert not any(x.get("set") for x in c.get("/api/secrets").json())  # sırlar taşınmaz
    assert (other / "users" / "1" / "tph.db").is_file()


# --- taşıma: sunucu yedeği (tar.gz) -----------------------------------------------------

def _fake_server_archive(tmp_path: Path, monkeypatch) -> Path:
    """Sunucu yedeğinin yapısında sahte mini arşiv (Deniz Yılmaz), başka anahtarla şifreli sır.
    Şema gerçek uygulamadan gelir: sahte sunucu kökü uygulamayla bir kez açılır."""
    from cryptography.fernet import Fernet

    from app.main import app

    src = tmp_path / "srv" / "data"
    src.mkdir(parents=True)
    with tenancy.use_legacy():
        from app.config import settings
        real_root = object.__getattribute__(settings, "__dict__")["DATA_DIR"]
    _setraw(monkeypatch, "DATA_DIR", str(src))
    with TestClient(app):
        pass
    _setraw(monkeypatch, "DATA_DIR", real_root)
    u = src / "users" / "1"
    (u / "profile").mkdir(parents=True, exist_ok=True)
    (u / "browser_profile").mkdir()
    (u / "browser_profile" / "Cookies").write_text("sunucu")
    (u / "browser_profile.lock").write_text("x")
    (u / "profile" / "cv.pdf").write_bytes(b"%PDF-1.4 sahte")
    (src / "shared" / "companies").mkdir(parents=True)
    (src / "shared" / "companies" / "tk.json").write_text("[]")
    (src / "logos").mkdir()
    (src / "logos" / "acme.png").write_bytes(b"png")
    (src / "migration_backup").mkdir()
    (src / "MIGRATED.json").write_text("{}")
    (src / "setup_code.txt").write_text("KOD")
    sh = sqlite3.connect(src / "shared.db")
    sh.execute("UPDATE users SET email='deniz@example.com', name='Deniz Yılmaz', password_hash='argon2-sahte'")
    sh.execute("INSERT INTO users VALUES (2,'diger@example.com','Diğer','x',0,'2026-01-01',NULL)")
    sh.execute("CREATE TABLE auth_tokens (token_hash TEXT PRIMARY KEY, user_id INTEGER, created_at TEXT, expires_at TEXT)")
    sh.execute("INSERT INTO auth_tokens VALUES ('h',1,'a','b')")
    sh.commit()
    sh.close()
    db = sqlite3.connect(u / "tph.db")
    db.execute("DELETE FROM jobs")
    db.executemany("INSERT INTO jobs (id, source, external_id, url, title) VALUES (?,?,?,?,?)",
                   [("j1", "t", "1", "https://ex.com/1", "Backend"), ("j2", "t", "2", "https://ex.com/2", "Veri")])
    db.execute("INSERT INTO applications (company, position, source_ref) VALUES ('Acme','Backend','t:1')")
    db.execute("INSERT INTO knowledge_docs (filename, kind, size, content, created_at) "
               "VALUES ('hayat.md','md',12,'Deniz Yılmaz','2026-01-01')")
    db.execute("CREATE TABLE IF NOT EXISTS secrets (name TEXT PRIMARY KEY, value_enc BLOB NOT NULL, updated_at TEXT NOT NULL)")
    db.execute("INSERT INTO secrets VALUES ('provider:abc:api_key', ?, 'x')",
               (Fernet(Fernet.generate_key()).encrypt(b"SUNUCU-SIRRI"),))
    db.commit()
    db.close()
    arc = tmp_path / "data.tar.gz"
    with tarfile.open(arc, "w:gz") as tf:
        tf.add(src, arcname="data")
    return arc


def test_server_backup_import_roundtrip(local_root, tmp_path, monkeypatch):
    from app.main import app
    from app.platform.server_import import import_server_backup, summary_text

    arc = _fake_server_archive(tmp_path, monkeypatch)
    with TestClient(app) as c:  # önce boş bir yerel kurulum
        c.put("/api/settings", json={"daily_email_limit": 2})
    res = import_server_backup(arc, local_root)
    assert res["jobs"] == 2 and res["applications"] == 1
    assert res["life_document"] is True and res["cv"] is True
    assert res["reenter_secrets"] == ["provider:abc:api_key"]
    assert res["backup"] and Path(res["backup"]).is_dir()
    assert (Path(res["backup"]) / "users" / "1" / "tph.db").is_file()  # eski yerel veri yedekte
    text = summary_text(res)
    assert "2 ilan, 1 başvuru" in text and "SUNUCU-SIRRI" not in text
    u = local_root / "users" / "1"
    assert (u / "profile" / "cv.pdf").is_file() and (local_root / "logos" / "acme.png").is_file()
    assert (local_root / "shared" / "companies" / "tk.json").is_file()
    for junk in (u / "browser_profile", u / "browser_profile.lock", local_root / "migration_backup",
                 local_root / "MIGRATED.json", local_root / "setup_code.txt"):
        assert not junk.exists(), junk
    with closing(sqlite3.connect(local_root / "shared.db")) as sh:
        assert [r[0] for r in sh.execute("SELECT id FROM users")] == [1]
        assert sh.execute("SELECT COUNT(*) FROM auth_tokens").fetchone()[0] == 0
    with closing(sqlite3.connect(u / "tph.db")) as db:
        assert db.execute("SELECT COUNT(*) FROM secrets").fetchone()[0] == 0
    # taşınan veriyle uygulama açılır
    with TestClient(app) as c:
        assert c.get("/api/settings").status_code == 200
        assert tenancy.user_ids() == [1]


def test_server_backup_rejects_non_backup(local_root, tmp_path):
    from app.platform.server_import import ImportErrorTPH, import_server_backup

    arc = tmp_path / "x.tar.gz"
    (tmp_path / "bos").mkdir()
    (tmp_path / "bos" / "a.txt").write_text("x")
    with tarfile.open(arc, "w:gz") as tf:
        tf.add(tmp_path / "bos", arcname="bos")
    with pytest.raises(ImportErrorTPH):
        import_server_backup(arc, local_root)
    assert not any(p.name.startswith("a-yedek") for p in tmp_path.iterdir())
