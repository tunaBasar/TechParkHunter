"""Kullanıcı bağlamı (yerel masaüstünde tek kullanıcı, id 1): bağlamsız erişim, yerel kullanıcı
hazırlığı, arka plan görevi, zamanlayıcı, ortak toplama. Gerçek kullanıcı dizinleriyle (LEGACY değil)
çalışır: `multiuser` fixture'ı. Giriş, davet, yönetici ve hesap uçları 2026-12-16'da kaldırıldı."""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.platform import local, tenancy
from app.platform import db as platform_db
from app.platform import secrets as secrets_mod


def _setraw(monkeypatch, name, value):
    """Ham ayarı değiştirir (monkeypatch eski değeri okurken bağlam ister)."""
    from app.config import settings

    with tenancy.use_legacy():
        monkeypatch.setattr(settings, name, value)


@pytest.fixture
def multiuser(tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    _setraw(monkeypatch, "DATA_DIR", str(root))
    _setraw(monkeypatch, "DATABASE_URL", str(tmp_path / "eski_yok.db"))
    _setraw(monkeypatch, "WEB_DIST", str(tmp_path / "dist_yok"))
    monkeypatch.setenv("TPH_MASTER_KEY", "test-key")
    platform_db.set_db_path(None)
    secrets_mod.reset_secret_store()

    def no_net(*a, **k):
        raise OSError("testte ağ yok")

    import app.jobs.sources as src
    monkeypatch.setattr(src, "_fetch", no_net)
    yield root
    secrets_mod.reset_secret_store()


@pytest.fixture
def app_client(multiuser, monkeypatch):
    """Ürün API'si yerelde hep id 1 kullanır. Eski yalıtım regresyon testleri yalnız
    test içi ContextVar ile ikinci depolamayı seçebilir (üründe header/token yok)."""
    import contextvars
    from app.main import app

    selected = contextvars.ContextVar("test_storage_user", default=1)
    monkeypatch.setattr(local, "context", lambda: tenancy.UserCtx(selected.get()))

    class StorageTestClient(TestClient):
        def request(self, *args, **kwargs):
            headers = dict(kwargs.get("headers") or {})
            uid = int(headers.pop("X-Test-Storage-User", "1"))
            kwargs["headers"] = headers
            tok = selected.set(uid)
            try:
                return super().request(*args, **kwargs)
            finally:
                selected.reset(tok)

    with StorageTestClient(app) as c:
        yield c


def _h(uid):
    return {"X-Test-Storage-User": str(uid)}  # yalnız StorageTestClient tüketir, API'ye gitmez


def _two_users(c):
    """Giriş/davet yok. Yalıtım regresyonları için doğrudan ikinci depolama hazırla."""
    if 2 not in tenancy.user_ids():
        asyncio.run(_make_user(2))
    return ({"token": 1, "user": {"id": 1}}, {"token": 2, "user": {"id": 2}})


async def _make_user(uid: int, *, seed: bool = True) -> int:
    """Testler için ek kullanıcı satırı + dizin (zamanlayıcının kullanıcı başına dolaşması)."""
    tenancy.init_shared()
    with tenancy.shared_connect() as c:
        c.execute("INSERT INTO users (id, email, name, password_hash, is_admin, created_at) VALUES (?,?,?,?,?,?)",
                  (uid, f"u{uid}@example.com", "", "", 0, datetime.now(timezone.utc).isoformat()))
    with tenancy.use_user(uid):
        await tenancy.init_user_storage()
        if seed:
            from app.platform import seed as seed_mod
            await seed_mod.seed_new_user()
    return uid


# --- bağlamsız erişim ---------------------------------------------------------

def test_no_context_access_raises(multiuser):
    from app.api.deps import get_job_store
    from app.config import settings

    assert tenancy.current_or_none() is None
    for name in ("DATA_DIR", "DATABASE_URL", "CV_INVENTORY_PATH", "BROWSER_PROFILE_DIR", "CV_PATH"):
        with pytest.raises(tenancy.NoUserContext):
            getattr(settings, name)
    with pytest.raises(tenancy.NoUserContext):
        platform_db.default_db_path()
    with pytest.raises(tenancy.NoUserContext):
        platform_db.default_data_dir()
    with pytest.raises(tenancy.NoUserContext):
        get_job_store()
    # Diğer ayarlar bağlamsız okunur; kök yalnız root_data_dir() ile.
    assert settings.APP_NAME
    assert tenancy.root_data_dir() == multiuser
    with tenancy.use_user(7):
        assert settings.DATABASE_URL == str(multiuser / "users" / "7" / "tph.db")
        assert settings.BROWSER_PROFILE_DIR == str(multiuser / "users" / "7" / "browser_profile")
        assert Path(settings.CV_INVENTORY_PATH).parts[-4:] == ("users", "7", "profile", "cv_inventory.yaml")
        assert platform_db.default_data_dir() == multiuser / "users" / "7"


# --- yerel kullanıcı -----------------------------------------------------------

def test_local_user_prepared_on_startup(app_client, multiuser):
    c = app_client
    assert (multiuser / "shared.db").is_file()
    assert (multiuser / "users" / "1" / "tph.db").is_file()
    assert tenancy.user_ids() == [1]
    assert not (multiuser / "setup_code.txt").exists()
    # giriş yok: istekler doğrudan kullanıcı 1'in verisini görür
    assert c.get("/api/settings").status_code == 200
    for method, url in (("get", "/api/auth/status"), ("post", "/api/auth/login"), ("post", "/api/auth/setup"),
                        ("post", "/api/auth/register"), ("get", "/api/auth/me"), ("get", "/api/admin/users"),
                        ("post", "/api/admin/invites"), ("delete", "/api/account"),
                        ("get", "/api/push/vapid-key"), ("post", "/api/push/subscribe")):
        assert getattr(c, method)(url).status_code in (404, 405), url


def test_ensure_local_user_idempotent(multiuser):
    async def go():
        assert await local.ensure_local_user(seed=False) is True
        assert await local.ensure_local_user(seed=False) is False
        assert tenancy.user_ids() == [1]
    asyncio.run(go())


def test_local_api_rejects_foreign_origin_and_host(app_client):
    c = app_client
    assert c.get("/api/settings", headers={"Origin": "https://evil.example"}).status_code == 403
    assert c.get("/api/settings", headers={"Origin": "http://127.0.0.1:8765"}).status_code == 200
    assert c.get("/api/settings", headers={"Origin": "chrome-extension://abcdef"}).status_code == 403
    assert c.get("/api/settings", headers={"Host": "evil.example"}).status_code == 403
    assert c.get("/health", headers={"Host": "localhost:8765"}).json()["status"] == "healthy"


def test_background_task_writes_to_owner_db(app_client, multiuser):
    """İstek bittikten sonra çalışan arka plan görevi (paket üretimi) yerel kullanıcının
    DB'sine yazar."""
    from app.apply import packets as pk

    c = app_client
    ha = {}
    job = c.post("/api/jobs/manual", headers=ha, json={"text": "Backend Developer Python " * 5,
                                                        "title": "Backend Developer", "company": "X"}).json()
    pid = c.post(f"/api/jobs/{job['id']}/packet", headers=ha, json={}).json()["id"]
    for _ in range(50):
        with tenancy.use_user(1):
            p = pk.get_packet(pid)
        if p["status"] != "generating":
            break
        time.sleep(0.1)
    assert p["status"] == "failed" and "sağlayıcı" in p["error"].lower()
    asyncio.run(_make_user(2, seed=False))
    with tenancy.use_user(2):
        pk.init()
        assert pk.get_packet(pid) is None


def test_local_user_starts_empty_without_personal_defaults(multiuser):
    from app.main import app

    tenancy.init_shared()
    with tenancy.shared_connect() as sc:
        sc.execute("INSERT INTO companies (id, name, source, notes, application_status) "
                   "VALUES ('o1', 'Ortak', 'tk', 'ortak listede not olmamalı', 'applied')")
    with TestClient(app) as c:
        assert c.get("/api/profile/prompt").json().get("text", "") == ""
        docs = c.get("/api/knowledge/docs").json()
        assert docs in ([], {"docs": []}) or not docs.get("docs")
        vals = c.get("/api/applicant").json()["values"]
        assert not any(vals.values())
        assert c.get("/api/ai/profile").json()["name"] == ""
        import sqlite3 as _sq
        from app.config import settings as _st
        with tenancy.use_user(1), _sq.connect(_st.DATABASE_URL) as _cx:
            status, notes = _cx.execute("SELECT application_status, notes FROM companies WHERE id='o1'").fetchone()
        assert status in ("not_applied", None) and notes in ("", None)
        assert c.get("/api/ai/email-preview/o1").status_code == 409


# --- (d) zamanlayıcı ----------------------------------------------------------------------

def test_scheduler_runs_per_user_and_isolates_errors(multiuser):
    from app.platform import scheduler

    async def go():
        tenancy.init_shared()
        u1 = await _make_user(1, seed=False)
        u2 = await _make_user(2, seed=False)
        seen = []

        async def job():
            uid = tenancy.current_user_id()
            seen.append(uid)
            if uid == u1:
                raise RuntimeError("bozuk")

        shared_seen = []

        async def shared_job():
            shared_seen.append(tenancy.current_or_none())

        old = dict(scheduler._jobs)
        scheduler._jobs.clear()
        try:
            scheduler.register_job("kisisel", job, interval=10)
            scheduler.register_job("ortak", shared_job, interval=10, scope="shared")
            ran = await scheduler.run_due(mono=time.monotonic() + 100)
        finally:
            scheduler._jobs.clear()
            scheduler._jobs.update(old)
        assert seen == [u1, u2]  # u1'in hatası u2'yi durdurmadı
        assert shared_seen == [None] and set(ran) == {"kisisel", "ortak"}

        # kullanıcı ayarından gelen saatler kullanıcı başına
        from app.platform.settings import set_setting
        with tenancy.use_user(u2):
            set_setting("collect_times", ["07:15"])
        hits = []

        async def coll():
            hits.append(tenancy.current_user_id())
        from app.platform.settings import get_setting
        scheduler._jobs.clear()
        try:
            scheduler.register_job("collect", coll, times=lambda: get_setting("collect_times"))
            await scheduler.run_due(now=datetime(2026, 12, 8, 7, 15))
            await scheduler.run_due(now=datetime(2026, 12, 8, 7, 15))  # aynı dakika tekrar çalışmaz
        finally:
            scheduler._jobs.clear()
            scheduler._jobs.update(old)
        assert hits == [u2]

    asyncio.run(go())


def test_shared_collect_fetches_once_and_distribution_keeps_user_fields(multiuser, monkeypatch):
    import app.jobs.sources as src
    from app.api.deps import get_db, get_job_store
    from app.config import settings
    from app.jobs.service import collect_and_score
    from app.platform.seed import distribute_companies
    from app.storage.models import Company, ScrapedData

    calls = []
    rss = ("<rss><channel><item><title>Acme: Backend Developer</title><link>https://ex.com/1</link>"
           "<guid>g1</guid><description>Python</description></item></channel></rss>").encode()

    def fake_fetch(url, timeout=20):
        calls.append(url)
        return rss

    monkeypatch.setattr(src, "_fetch", fake_fetch)

    async def go():
        u1 = await _make_user(1)
        u2 = await _make_user(2)

        async def collect():
            return await collect_and_score(settings.DATA_DIR, settings.CV_INVENTORY_PATH, get_job_store(),
                                           only=["wwr_backend"])
        res = await tenancy.for_each_user(collect)
        assert all(not isinstance(v, Exception) for v in res.values()), res
        assert calls == ["https://weworkremotely.com/categories/remote-back-end-programming-jobs.rss"]
        for uid in (u1, u2):
            with tenancy.use_user(uid):
                jobs = await get_job_store().list()
                jobs = jobs[0] if isinstance(jobs, tuple) else jobs
                assert [j.title for j in jobs] == ["Backend Developer"]
        with tenancy.shared_connect() as sc:
            assert sc.execute("SELECT COUNT(*) FROM shared_jobs").fetchone()[0] == 1

        # kullanıcı alanı korunur: u1 ilanı işaretler, yeniden dağıtım ezmez
        with tenancy.use_user(u1):
            jid = (await get_job_store().list())
            jid = (jid[0] if isinstance(jid, tuple) else jid)[0].id
            await get_job_store().update(jid, {"status": "shortlisted", "notes": "benim notum"})
        await tenancy.for_each_user(collect)
        with tenancy.use_user(u1):
            j = await get_job_store().get(jid)
            assert getattr(j.status, "value", j.status) == "shortlisted" and j.notes == "benim notum"

        # ortak firma taraması: ana liste + her kullanıcı, kullanıcı alanları korunur
        data = ScrapedData(source="tk", source_name="TK", scraped_at=datetime.now(), total_companies=1, companies=[Company(id="c1", name="Firma", description="ilk")])
        await distribute_companies(data)
        with tenancy.use_user(u2):
            await get_db().update_fields("c1", {"notes": "u2 notu"})
        data2 = ScrapedData(source="tk", source_name="TK", scraped_at=datetime.now(), total_companies=1, companies=[Company(id="c1", name="Firma", description="yeni")])
        await distribute_companies(data2)
        with tenancy.use_user(u2):
            c1 = await get_db().get_company("c1")
            assert c1["notes"] == "u2 notu" and c1["description"] == "yeni"
        with tenancy.use_user(u1):
            assert (await get_db().get_company("c1"))["notes"] in ("", None)

        # bir kullanıcının DB'si bozuksa diğerine dağıtım sürer
        Path(tenancy.user_db_path(u1)).write_bytes(b"bozuk dosya")
        data3 = ScrapedData(source="tk", source_name="TK", scraped_at=datetime.now(), total_companies=1, companies=[Company(id="c2", name="Yeni Firma")])
        await distribute_companies(data3)
        with tenancy.use_user(u2):
            assert await get_db().get_company("c2") is not None

    asyncio.run(go())
