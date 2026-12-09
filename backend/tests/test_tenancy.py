"""Çok kullanıcılı çekirdek: yalıtım, davet akışı, yönetici yetkileri, bağlam, zamanlayıcı,
taşıma. Gerçek kullanıcı dizinleriyle (LEGACY değil) çalışır: `multiuser` fixture'ı."""

from __future__ import annotations

import asyncio
import json
import re
import sqlite3
import time
from datetime import datetime
from pathlib import Path

import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.platform import auth, tenancy
from app.platform import db as platform_db
from app.platform import secrets as secrets_mod

M = "ZZGIZLIA"  # A kullanıcısının verisindeki işaret; B'nin hiçbir yanıtında geçmemeli
JOB_URL = "https://jobs.example.com/zz/42"
PW_A, PW_B = "parola-aaaa-1", "parola-bbbb-1"


def _setraw(monkeypatch, name, value):
    """Ham ayarı değiştirir (monkeypatch eski değeri okurken bağlam ister)."""
    from app.config import settings

    with tenancy.use_legacy():
        monkeypatch.setattr(settings, name, value)


@pytest.fixture
def multiuser(tmp_path, monkeypatch):
    from app.config import settings

    root = tmp_path / "root"
    root.mkdir()
    _setraw(monkeypatch, "DATA_DIR", str(root))
    _setraw(monkeypatch, "DATABASE_URL", str(tmp_path / "eski_yok.db"))
    monkeypatch.setattr(settings, "AUTH_REQUIRED", True)
    monkeypatch.setattr(settings, "MCP_PUBLIC_URL", "http://localhost")
    monkeypatch.setenv("TPH_MASTER_KEY", "test-key")
    monkeypatch.setenv("TPH_SETUP_CODE", "KOD123")
    platform_db.set_db_path(None)
    secrets_mod.reset_secret_store()
    auth.reset_rate_limit()
    auth._last_seen.clear()

    def no_net(*a, **k):
        raise OSError("testte ağ yok")

    import app.jobs.sources as src
    monkeypatch.setattr(src, "_fetch", no_net)
    yield root
    secrets_mod.reset_secret_store()


@pytest.fixture
def app_client(multiuser):
    from app.main import app

    with TestClient(app) as c:
        yield c


def _h(tok):
    return {"Authorization": f"Bearer {tok}"}


def _setup_admin(c, email="a@example.com"):
    r = c.post("/api/auth/setup", json={"setup_code": "KOD123", "email": email, "name": "Ayşe", "password": PW_A})
    assert r.status_code == 200, r.text
    return r.json()


def _invite(c, admin_tok, note=""):
    r = c.post("/api/admin/invites", json={"note": note}, headers=_h(admin_tok))
    assert r.status_code == 200, r.text
    return r.json()["code"]


def _register(c, code, email="b@example.com", pw=PW_B):
    return c.post("/api/auth/register", json={"invite_code": code, "email": email, "name": "Bora", "password": pw})


def _two_users(c):
    a = _setup_admin(c)
    b = _register(c, _invite(c, a["token"]))
    assert b.status_code == 200, b.text
    return a, b.json()


# --- (e) bağlamsız erişim ---------------------------------------------------------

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
        assert settings.CV_INVENTORY_PATH.endswith("users/7/profile/cv_inventory.yaml")
        assert platform_db.default_data_dir() == multiuser / "users" / "7"


def test_legacy_layout_refuses_start(multiuser, tmp_path, monkeypatch):
    from app.config import settings
    from app.main import app

    old = tmp_path / "eski.db"
    sqlite3.connect(old).execute("CREATE TABLE companies (id TEXT)").connection.commit()
    _setraw(monkeypatch, "DATABASE_URL", str(old))
    msg = tenancy.legacy_layout_pending()
    assert msg and "migrate_to_multiuser" in msg and "--apply" in msg
    with pytest.raises(RuntimeError):
        with TestClient(app):
            pass


# --- (b) davet akışı, yönetici, hesap -------------------------------------------------

def test_status_and_setup_contract(app_client):
    c = app_client
    assert c.get("/api/auth/status").json() == {"initialized": False, "setup_code_required": True,
                                                "registration": "invite"}
    a = _setup_admin(c)
    assert set(a) == {"token", "expires_at", "user"}
    assert a["user"] == {"id": 1, "email": "a@example.com", "name": "Ayşe", "is_admin": True,
                         "created_at": a["user"]["created_at"]}
    me = c.get("/api/auth/me", headers=_h(a["token"])).json()
    assert me == a["user"]
    assert c.get("/api/auth/me").status_code == 401
    assert c.get("/api/auth/status").json()["initialized"] is True


def test_invite_flow(app_client):
    c = app_client
    a = _setup_admin(c)
    code = _invite(c, a["token"], note="Bora için")
    lst = c.get("/api/admin/invites", headers=_h(a["token"])).json()
    assert lst[0]["code"] == code and lst[0]["note"] == "Bora için" and lst[0]["used_by"] is None
    # geçersiz kod
    assert _register(c, "yok-boyle-kod").status_code == 403
    # e-posta küçük harfe çevrilir, tek kullanım
    r = _register(c, code, email="  Bora@Example.COM ")
    assert r.status_code == 200, r.text
    assert r.json()["user"]["email"] == "bora@example.com" and r.json()["user"]["is_admin"] is False
    assert _register(c, code, email="c@example.com").status_code == 403
    used = [i for i in c.get("/api/admin/invites", headers=_h(a["token"])).json() if i["code"] == code][0]
    assert used["used_by"] == r.json()["user"]["id"]
    # e-posta benzersiz
    code2 = _invite(c, a["token"])
    assert _register(c, code2, email="bora@example.com").status_code == 409
    # davet hâlâ kullanılabilir (çakışma daveti yakmaz)
    assert _register(c, code2, email="c@example.com").status_code == 200
    # süresi dolmuş davet
    code3 = _invite(c, a["token"])
    with tenancy.shared_connect() as sc:
        sc.execute("UPDATE invites SET expires_at='2000-01-01T00:00:00+00:00' WHERE code=?", (code3,))
    assert _register(c, code3, email="d@example.com").status_code == 403
    # silinen davet
    code4 = _invite(c, a["token"])
    assert c.delete(f"/api/admin/invites/{code4}", headers=_h(a["token"])).status_code == 200
    assert _register(c, code4, email="e@example.com").status_code == 403
    # kısa şifre
    code5 = _invite(c, a["token"])
    assert _register(c, code5, email="f@example.com", pw="kisa").status_code == 400
    # yeni kullanıcı e-postayla girer
    assert c.post("/api/auth/login", json={"email": "BORA@example.com", "password": PW_B}).status_code == 200
    assert c.post("/api/auth/login", json={"email": "bora@example.com", "password": PW_A}).status_code == 401


def test_admin_permissions_and_account_delete(app_client, multiuser):
    c = app_client
    a, b = _two_users(c)
    ha, hb = _h(a["token"]), _h(b["token"])
    bid = b["user"]["id"]
    for method, path in [("get", "/api/admin/users"), ("get", "/api/admin/invites"),
                         ("post", "/api/admin/invites"), ("delete", "/api/admin/invites/x"),
                         ("delete", "/api/admin/users/1")]:
        assert getattr(c, method)(path, headers=hb).status_code == 403, path
    # FCM hizmet hesabı sunucu düzeyi: yalnız yönetici
    assert c.put("/api/push/fcm", json={"type": "service_account"}, headers=hb).status_code == 403
    assert c.delete("/api/push/fcm", headers=hb).status_code == 403
    users = c.get("/api/admin/users", headers=ha).json()
    assert [u["id"] for u in users] == [1, bid] and set(users[0]) == {
        "id", "email", "name", "is_admin", "created_at", "last_seen"}
    # yönetici kendini silemez (iki yoldan da)
    assert c.delete("/api/admin/users/1", headers=ha).status_code == 400
    assert c.request("DELETE", "/api/account", json={"password": PW_A}, headers=ha).status_code == 400
    # yanlış şifre 403 (401 değil: istemci oturumu kapatmasın)
    r = c.request("DELETE", "/api/account", json={"password": "yanlis-sifre"}, headers=hb)
    assert r.status_code == 403 and r.json()["detail"] == "Şifre hatalı."
    r = c.post("/api/auth/password", json={"current_password": "yanlis-sifre", "new_password": "yeni-parola-1"},
               headers=hb)
    assert r.status_code == 403 and r.json()["detail"] == "Şifre hatalı."
    udir = multiuser / "users" / str(bid)
    assert (udir / "tph.db").exists()
    assert c.request("DELETE", "/api/account", json={"password": PW_B}, headers=hb).status_code == 200
    assert not udir.exists()
    assert c.get("/api/settings", headers=hb).status_code == 401  # belirteç de gitti
    assert c.post("/api/auth/login", json={"email": "b@example.com", "password": PW_B}).status_code == 401
    # yönetici başka kullanıcıyı siler
    code = _invite(c, a["token"])
    cid = _register(c, code, email="c@example.com").json()["user"]["id"]
    assert (multiuser / "users" / str(cid)).exists()
    assert c.delete(f"/api/admin/users/{cid}", headers=ha).status_code == 200
    assert not (multiuser / "users" / str(cid)).exists()
    assert c.delete(f"/api/admin/users/{cid}", headers=ha).status_code == 404


def test_password_change(app_client):
    c = app_client
    a = _setup_admin(c)
    other = c.post("/api/auth/login", json={"email": "a@example.com", "password": PW_A}).json()["token"]
    r = c.post("/api/auth/password", json={"current_password": PW_A, "new_password": "yeni-parola-1"},
               headers=_h(a["token"]))
    assert r.status_code == 200
    assert c.get("/api/settings", headers=_h(a["token"])).status_code == 200  # bu oturum kalır
    assert c.get("/api/settings", headers=_h(other)).status_code == 401  # diğerleri kapanır
    assert c.post("/api/auth/login", json={"email": "a@example.com", "password": "yeni-parola-1"}).status_code == 200


# --- (c) geçiş dönemi: yalnız şifreyle giriş yalnız yöneticiye --------------------------

def test_password_only_login_admin_only(app_client):
    c = app_client
    a, b = _two_users(c)
    r = c.post("/api/auth/login", json={"password": PW_A})
    assert r.status_code == 200 and r.json()["user"]["id"] == 1
    assert c.post("/api/auth/login", json={"password": PW_B}).status_code == 401
    assert c.post("/api/auth/login", json={"email": "b@example.com", "password": PW_B}).json()["user"]["id"] == b["user"]["id"]


def test_login_rate_limit_kept(app_client):
    c = app_client
    _setup_admin(c)
    codes = [c.post("/api/auth/login", json={"email": "a@example.com", "password": "x"}).status_code
             for _ in range(7)]
    assert codes[:5] == [401] * 5 and codes[5] == 429


# --- (a) yalıtım: bütün GET uçları -------------------------------------------------------

def _make_data_for_a(c, ha, aid, root):
    """A ile her türden veri üretir; dönen sözlük yol parametreleri için kimlikler."""
    from app.mcp import store as mcp_store
    from app.platform import applications as apps
    from app.platform import push

    ids = {}
    r = c.post("/api/jobs/manual", headers=ha, json={
        "text": f"{M} Backend Developer ilanı. Python ve FastAPI ile servis geliştirme. " * 3,
        "title": f"{M} Backend Developer", "url": JOB_URL, "company": f"{M} Yazılım A.Ş.", "location": "Ankara"})
    assert r.status_code in (200, 201), r.text
    ids["job_id"] = r.json()["id"]
    # Arama planı ve telefon toplaması (LinkedIn): plan, phone-sources, sites/status, activity
    r = c.put("/api/search-plan", headers=ha, json={"keywords": [f"{M} backend"],
                                                     "places": [{"name": f"{M}şehir", "mode": "office"}]})
    assert r.status_code == 200, r.text
    r = c.post("/api/jobs/ingest", headers=ha, json={"site": "linkedin", "jobs": [{
        "external_id": "4100000001", "title": f"{M} Go Developer", "company": f"{M} Ltd",
        "url": "https://www.linkedin.com/jobs/view/4100000001"}]})
    assert r.status_code == 200 and r.json()["created"] == 1, r.text
    r = c.post(f"/api/jobs/{ids['job_id']}/packet", headers=ha, json={})
    assert r.status_code == 200, r.text
    ids["packet_id"] = r.json()["id"]
    assert c.put("/api/profile/prompt", headers=ha, json={"text": f"{M} arama profili: Ankara backend"}).status_code == 200
    r = c.post("/api/knowledge/docs", headers=ha,
               files={"file": (f"{M}_hayat_belgesi.md", f"# Hayat Belgesi\n{M} gizli deneyim\n".encode(), "text/markdown")})
    assert r.status_code == 201, r.text
    r = c.post("/api/ai/providers", headers=ha, json={"type": "anthropic", "mode": "api_key",
                                                       "label": f"{M} saglayici", "secret": f"sk-{M}"})
    assert r.status_code in (200, 201), r.text
    assert c.put("/api/settings", headers=ha, json={"collect_times": ["01:23"]}).status_code == 200
    assert c.put(f"/api/secrets/{M}_ozel", headers=ha, json={"value": f"{M}-deger"}).status_code == 200
    r = c.put("/api/applicant", headers=ha, json={"values": {"first_name": M, "email": f"{M.lower()}@example.com"}})
    assert r.status_code == 200, r.text
    r = c.post("/api/fill/saved-answers", headers=ha, json={"items": [{"question": f"{M} sorusu", "value": f"{M} cevabı"}]})
    assert r.status_code == 200, r.text
    assert c.post("/api/push/devices", headers=ha, json={"token": f"{M}-fcm", "platform": "android"}).status_code == 200
    # Ana firma listesinden gelen ortak firmaya A not düşer
    r = c.get("/api/companies/", headers=ha).json()
    comp = (r.get("companies") or r.get("items") or [])[0]
    ids["company_id"] = comp["id"]
    assert c.patch(f"/api/companies/{comp['id']}", headers=ha,
                   json={"notes": f"{M} notu", "application_status": "applied"}).status_code == 200
    with tenancy.use_user(aid):
        apps.insert_records([{"company": f"{M} Ltd", "position": "Backend", "channel": "email",
                              "location": "Ankara", "applied_at": "2026-12-01", "status": "applied",
                              "notes": M, "source_ref": f"job:{ids['job_id']}", "cv_path": ""}])
        from app.outreach import store as ostore
        ids["item_id"] = ostore.create_item({"type": "email", "job_id": ids["job_id"], "company": M,
                                             "to_addr": "ik@example.com", "subject": M, "body": M})
        push.record_notification(f"{M} bildirim", M, f"/ilan/{ids['job_id']}")
        from app.alerts.store import AlertStore
        from app.config import settings
        asyncio.run(AlertStore(settings.DATABASE_URL).propose("linkedin", f"{M} sorgu"))
        (Path(settings.DATA_DIR) / "applications" / ids["job_id"]).mkdir(parents=True, exist_ok=True)
        (Path(settings.DATA_DIR) / "applications" / comp["id"]).mkdir(parents=True, exist_ok=True)
        (Path(settings.DATA_DIR) / "applications" / comp["id"] / "brief.md").write_text(f"{M} brief")
        from app.mcp import store as ms
        ms.backup_profile(f"{M} eski profil")
        # Telefonu bekleyen arama çalışması: phone-sources yalnız bu varken dolu döner
        from app.search import runs
        r = runs.create()
        runs._update(r["id"], status="waiting_phone", phase="internet", extra_queries=[f"{M} ipucu"])
        runs._live[runs._key(r["id"])] = _NeverDone()
        ids["run_id"] = r["id"]
        from app.alerts import notifications as nt
        nt.add_items([{"package": "com.linkedin.android", "app": "LinkedIn", "title": f"{M} bildirim",
                       "text": f"{M} Backend", "posted_at": None}])
    mcp_store.save_client("cli-a", {"client_id": "cli-a", "client_name": f"{M} Claude",
                                    "redirect_uris": ["https://claude.ai/api/mcp/auth_callback"]})
    mcp_store.issue_tokens("cli-a", [], None, aid)
    return ids


class _NeverDone:
    def done(self):
        return False


def _get_routes(app):
    return sorted(p for p, ops in app.openapi()["paths"].items() if "get" in ops)


def test_isolation_all_get_endpoints(app_client, multiuser):
    from app.main import app

    c = app_client
    # Ortak ana firma listesinde bir firma (yeni kullanıcılara tohumlanır)
    tenancy.init_shared()
    with tenancy.shared_connect() as sc:
        sc.execute("INSERT INTO companies (id, name, source) VALUES ('ortak-1', 'Ortak Firma', 'teknokent')")
    a, b = _two_users(c)
    ha, hb = _h(a["token"]), _h(b["token"])
    ids = _make_data_for_a(c, ha, a["user"]["id"], multiuser)
    time.sleep(0.3)  # paket üretimi (sağlayıcısız) arka planda biter

    # İşaretin gerçekten A'nın yanıtlarında göründüğünü doğrula (testin kör olmadığı)
    seen_by_a = 0
    for path in ["/api/jobs/", "/api/profile/prompt", "/api/knowledge/docs", "/api/ai/providers",
                 "/api/secrets", "/api/notifications", "/api/applications", "/api/queue",
                 "/api/mcp/clients", "/api/applicant", f"/api/companies/{ids['company_id']}", "/api/alerts",
                 "/api/fill/saved-answers", "/api/fill/profile", "/api/search-plan", "/api/jobs/phone-sources",
                 "/api/search/runs/latest", "/api/alerts/notifications", "/api/activity/today"]:
        r = c.get(path, headers=ha)
        assert r.status_code == 200, (path, r.text)
        seen_by_a += M in r.text
    assert seen_by_a == 19

    routes = _get_routes(app)
    fill = {"job_id": ids["job_id"], "packet_id": ids["packet_id"], "company_id": ids["company_id"],
            "session_id": "x", "key": "x", "code": "x", "user_id": "1"}
    checked = []
    for path in routes:
            url = re.sub(r"\{(\w+)\}", lambda m: fill.get(m.group(1), "x"), path)
            r = c.get(url, headers=hb)
            assert r.status_code < 500, (url, r.status_code, r.text[:300])
            body = r.content
            assert M.encode() not in body and M.lower().encode() not in body, (url, body[:300])
            assert b"01:23" not in body, url
            if ("{job_id}" in path or "{packet_id}" in path) and "/live/" not in path \
                    and not path.endswith("/outreach"):  # outreach: ilan yoksa boş kişi listesi (200)
                assert r.status_code in (400, 404, 409), (url, r.status_code)
            checked.append(url)
    assert len(checked) == len(routes) >= 40
    # lookup: A kendi ilanını bulur, B bulamaz
    assert c.get("/api/jobs/lookup", params={"url": JOB_URL}, headers=ha).json() == {"job_id": ids["job_id"]}
    assert c.get("/api/jobs/lookup", params={"url": JOB_URL}, headers=hb).json() == {"job_id": None}
    # B, A'nın MCP istemcisini iptal edemez; A edebilir
    assert c.delete("/api/mcp/clients/cli-a", headers=hb).status_code == 404
    assert c.delete("/api/mcp/clients/cli-a", headers=ha).status_code == 200
    # Dışa aktarma yalnız kendi verisi
    assert M.encode() not in c.get("/api/export", headers=hb).content
    print(f"\nyalıtım: {len(checked)} GET ucu B ile çağrıldı")


def test_background_task_writes_to_owner_db(app_client, multiuser):
    """İstek bittikten sonra çalışan arka plan görevi (paket üretimi) doğru kullanıcının
    DB'sine yazar."""
    from app.apply import packets as pk

    c = app_client
    a, b = _two_users(c)
    ha = _h(a["token"])
    job = c.post("/api/jobs/manual", headers=ha, json={"text": "Backend Developer Python " * 5,
                                                        "title": "Backend Developer", "company": "X"}).json()
    pid = c.post(f"/api/jobs/{job['id']}/packet", headers=ha, json={}).json()["id"]
    for _ in range(50):
        with tenancy.use_user(a["user"]["id"]):
            p = pk.get_packet(pid)
        if p["status"] != "generating":
            break
        time.sleep(0.1)
    assert p["status"] == "failed" and "sağlayıcı" in p["error"].lower()
    with tenancy.use_user(b["user"]["id"]):
        pk.init()
        assert pk.get_packet(pid) is None


def test_new_user_starts_empty_without_personal_defaults(app_client, multiuser):
    c = app_client
    tenancy.init_shared()
    with tenancy.shared_connect() as sc:
        sc.execute("INSERT INTO companies (id, name, source, notes, application_status) "
                   "VALUES ('o1', 'Ortak', 'tk', 'ortak listede not olmamalı', 'applied')")
    a, b = _two_users(c)
    hb = _h(b["token"])
    assert c.get("/api/profile/prompt", headers=hb).json().get("text", "") == ""
    assert c.get("/api/knowledge/docs", headers=hb).json() in ([], {"docs": []}) or \
        not c.get("/api/knowledge/docs", headers=hb).json().get("docs")
    vals = c.get("/api/applicant", headers=hb).json()["values"]
    assert not any(vals.values())
    assert c.get("/api/ai/profile", headers=hb).json()["name"] == ""
    comp = c.get("/api/companies/o1", headers=hb).json()
    assert comp["application_status"] == "not_applied" and comp["notes"] == ""
    assert c.get("/api/ai/email-preview/o1", headers=hb).status_code == 409


# --- (d) zamanlayıcı ----------------------------------------------------------------------

def test_scheduler_runs_per_user_and_isolates_errors(multiuser):
    from app.platform import scheduler

    async def go():
        tenancy.init_shared()
        u1 = await auth.create_user("x@example.com", "X", "parola-xxxx-1", True, seed=False)
        u2 = await auth.create_user("y@example.com", "Y", "parola-yyyy-1", False, seed=False)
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
        u1 = await auth.create_user("x@example.com", "X", "parola-xxxx-1", True)
        u2 = await auth.create_user("y@example.com", "Y", "parola-yyyy-1", False)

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


# --- MCP: belirteç kullanıcıya bağlı, araçlar o kullanıcının bağlamında ---------------------

def test_mcp_tools_run_in_token_owner_context(app_client):
    from app.mcp import store as mcp_store

    c = app_client
    a, b = _two_users(c)
    hb = _h(b["token"])
    assert c.put("/api/profile/prompt", headers=hb, json={"text": "B'nin profili: Bursa"}).status_code == 200
    assert c.put("/api/profile/prompt", headers=_h(a["token"]), json={"text": "A profili"}).status_code == 200
    mcp_store.save_client("cli-b", {"client_id": "cli-b", "client_name": "Claude",
                                    "redirect_uris": ["https://claude.ai/api/mcp/auth_callback"]})
    tok = mcp_store.issue_tokens("cli-b", [], None, b["user"]["id"])["access_token"]
    hdr = {"Authorization": f"Bearer {tok}", "Accept": "application/json, text/event-stream",
           "Content-Type": "application/json", "MCP-Protocol-Version": "2025-06-18"}

    def rpc(method, params, i):
        r = c.post("/mcp", headers=hdr, json={"jsonrpc": "2.0", "id": i, "method": method, "params": params})
        assert r.status_code == 200, r.text
        text = r.text
        if text.startswith("event:") or "data:" in text:
            text = [ln[5:].strip() for ln in text.splitlines() if ln.startswith("data:")][-1]
        return json.loads(text)

    rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                       "clientInfo": {"name": "t", "version": "1"}}, 1)
    tools = {t["name"] for t in rpc("tools/list", {}, 2)["result"]["tools"]}
    name = next(n for n in ("get_search_profile", "read_search_profile", "get_profile") if n in tools)
    out = rpc("tools/call", {"name": name, "arguments": {}}, 3)
    assert "Bursa" in json.dumps(out, ensure_ascii=False) and "A profili" not in json.dumps(out, ensure_ascii=False)


def test_mcp_consent_requires_email_password(app_client):
    from app.mcp import oauth

    c = app_client
    a, b = _two_users(c)
    assert oauth._verify_user("b@example.com", PW_B) == b["user"]["id"]
    assert oauth._verify_user("b@example.com", PW_A) is None
    assert oauth._verify_user("", PW_A) == 1  # eski bağlayıcı akışı: yalnız yönetici
    assert oauth._verify_user("", PW_B) is None


# --- (f) taşıma -------------------------------------------------------------------------------

def _legacy_install(tmp_path):
    """Sahte kişiyle eski tek kullanıcılı kurulum: DB (auth_user + companies + profil) ve veri dizini."""
    data = tmp_path / "data"
    (data / "profile").mkdir(parents=True)
    (data / "profile" / "hayat_belgesi.md").write_text("# Hayat Belgesi\nÖrnek Kişi deneyimi\n")
    (data / "browser_profile").mkdir()
    (data / "browser_profile" / "Cookies").write_text("x")
    (data / "companies").mkdir()
    (data / "companies" / "tk.json").write_text("{}")
    (data / "secret.key").write_bytes(b"anahtar")
    db = tmp_path / "eski.db"
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE auth_user (id INTEGER PRIMARY KEY CHECK (id = 1), password_hash TEXT NOT NULL)")
    c.execute("CREATE TABLE auth_tokens (token_hash TEXT PRIMARY KEY, created_at TEXT NOT NULL, expires_at TEXT NOT NULL)")
    c.execute("INSERT INTO auth_user VALUES (1, ?)", (PasswordHasher().hash("eski-parola-1"),))
    from app.storage.db import CREATE_TABLE_SQL
    c.execute(CREATE_TABLE_SQL)
    for i in range(5):
        c.execute("INSERT INTO companies (id, name, source, notes) VALUES (?,?,?,?)", (f"c{i}", f"F{i}", "tk", "not"))
    c.execute("CREATE TABLE search_profile (id INTEGER PRIMARY KEY, text TEXT)")
    c.execute("INSERT INTO search_profile VALUES (1, 'Örnek profil')")
    c.commit()
    c.close()
    return data, db


def test_migration_dry_run_apply_idempotent(tmp_path, monkeypatch, multiuser):
    from app.config import settings
    from app.platform import push
    from app.platform.secrets import SecretStore
    from scripts import migrate_to_multiuser as mig

    data, db = _legacy_install(tmp_path)
    # Eski DB'de FCM hizmet hesabı (eski tek kullanıcılı SecretStore ile şifreli)
    old_store = SecretStore(db_path=str(db))
    old_store.set(push.FCM_SECRET, json.dumps({"type": "service_account", "project_id": "ornek-proje",
                                               "private_key": "-----BEGIN PRIVATE KEY-----x"}))
    old_store.set("gmail_app_password", "kisisel")
    _setraw(monkeypatch, "DATA_DIR", str(data))
    _setraw(monkeypatch, "DATABASE_URL", str(db))
    before = sorted(p.name for p in data.iterdir())
    dry = mig.run("Tuna@Example.com", "Örnek", apply=False)
    assert dry["steps"] and not dry["changed"]
    assert sorted(p.name for p in data.iterdir()) == before and not (data / "shared.db").exists()

    res = mig.run("Tuna@Example.com", "Örnek", apply=True)
    assert res["changed"]
    assert (data / "users" / "1" / "tph.db").exists()
    assert (data / "users" / "1" / "profile" / "hayat_belgesi.md").exists()
    assert (data / "users" / "1" / "browser_profile" / "Cookies").exists()
    assert (data / "secret.key").exists() and not (data / "users" / "1" / "secret.key").exists()
    assert (data / "shared" / "companies" / "tk.json").exists()
    assert db.exists()  # kaynak DB yerinde kalır
    u = sqlite3.connect(data / "users" / "1" / "tph.db")
    tables = {r[0] for r in u.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "auth_user" not in tables and "companies" in tables
    assert u.execute("SELECT COUNT(*) FROM companies").fetchone()[0] == 5
    u.close()
    with tenancy.shared_connect() as sc:
        row = sc.execute("SELECT * FROM users WHERE id=1").fetchone()
        assert row["email"] == "tuna@example.com" and row["is_admin"] == 1
        assert sc.execute("SELECT COUNT(*) FROM companies").fetchone()[0] == 5
        assert sc.execute("SELECT notes FROM companies LIMIT 1").fetchone()[0] in ("", None)
    # FCM sırrı ortak dosyada, kullanıcı kopyasında yok; kişisel sır kullanıcıda kalır
    secrets_mod.reset_secret_store()
    assert push.fcm_status() == {"fcm_configured": True, "fcm_project_id": "ornek-proje"}
    u = sqlite3.connect(data / "users" / "1" / "tph.db")
    names = {r[0] for r in u.execute("SELECT name FROM secrets")}
    u.close()
    assert push.FCM_SECRET not in names and "gmail_app_password" in names
    snapshot = sorted(str(p.relative_to(data)) for p in data.rglob("*") if "migration_backup" not in str(p))
    again = mig.run("Tuna@Example.com", "Örnek", apply=True)
    assert again == {"changed": False, "steps": []}
    assert sorted(str(p.relative_to(data)) for p in data.rglob("*") if "migration_backup" not in str(p)) == snapshot
    # eski şifreyle hem yalnız şifre hem e-postayla giriş
    assert tenancy.legacy_layout_pending() is None
    from app.main import app
    with TestClient(app) as c:
        r1 = c.post("/api/auth/login", json={"password": "eski-parola-1"})
        r2 = c.post("/api/auth/login", json={"email": "tuna@example.com", "password": "eski-parola-1"})
        assert r1.status_code == r2.status_code == 200
        h = _h(r2.json()["token"])
        assert c.get("/api/companies/stats", headers=h).status_code == 200
        assert c.get("/api/companies/", headers=h).json()["total"] == 5


import json as _json
from datetime import datetime as _dt, timezone as _tz


def test_activity_isolated_between_users(app_client, multiuser):
    from app.platform import tenancy

    c = app_client
    a, b = _two_users(c)
    ha, hb = _h(a["token"]), _h(b["token"])
    r = c.post("/api/jobs/manual", headers=ha, json={
        "text": f"{M} Backend ilanı. Python ve FastAPI. " * 4, "title": f"{M} Backend", "company": f"{M} Yazılım",
        "url": "https://jobs.example.com/zz/77"})
    jid = r.json()["id"]
    from app.api.deps import get_job_store
    with tenancy.use_user(a["user"]["id"]):
        asyncio.run(get_job_store().update(jid, {"ai_eval": {"decision": "apply", "score": 90,
                                                      "evaluated_at": _dt.now(_tz.utc).isoformat()}}))
    ra = c.get("/api/activity/today", headers=ha).json()
    rb = c.get("/api/activity/today", headers=hb).json()
    assert ra["evaluated"] == 1 and ra["recommended"] == 1 and M in _json.dumps(ra, ensure_ascii=False)
    assert rb["evaluated"] == 0 and rb["items"] == [] and M not in _json.dumps(rb, ensure_ascii=False)





def test_search_runs_and_notifications_isolated_between_users(app_client, multiuser, monkeypatch):
    from app.search import runs

    async def no_collect():
        return 0
    monkeypatch.setattr(runs, "collect_public", no_collect)
    monkeypatch.setattr(runs, "PHONE_TIMEOUT", 5.0)
    monkeypatch.setattr(runs, "PHONE_POLL", 0.02)
    c = app_client
    a, b = _two_users(c)
    ha, hb = _h(a["token"]), _h(b["token"])
    assert c.post("/api/alerts/notifications", headers=ha, json={"items": [
        {"package": "com.linkedin.android", "app": "LinkedIn", "title": f"{M} ilan", "text": M}]}).json()["created"] == 1
    ra = c.post("/api/search/runs", headers=ha, json={})
    assert ra.status_code == 200
    assert c.post("/api/search/runs", headers=ha, json={}).status_code == 409
    for _ in range(250):
        if c.get("/api/search/runs/latest", headers=ha).json()["status"] == "waiting_phone":
            break
        time.sleep(0.02)
    assert c.get("/api/jobs/phone-sources", headers=hb).json() == []  # B'nin çalışması yok
    assert c.get("/api/search/runs/latest", headers=hb).json() is None
    assert c.post(f"/api/search/runs/{ra.json()['id']}/phone-done", headers=hb, json={"found": 1}).status_code in (404, 409)
    assert c.get("/api/alerts/notifications", headers=hb).json() == {"items": []}
    assert c.get("/api/activity/today", headers=hb).json()["saved_waiting"] == 0
    rb = c.post("/api/search/runs", headers=hb, json={})  # A'nın çalışması B'yi engellemez
    assert rb.status_code == 200
    assert c.post(f"/api/search/runs/{ra.json()['id']}/phone-done", headers=ha, json={"found": 2}).status_code == 200
    for h in (ha, hb):
        for _ in range(400):
            if c.get("/api/search/runs/latest", headers=h).json()["status"] in ("done", "error"):
                break
            if h is hb and c.get("/api/search/runs/latest", headers=h).json()["status"] == "waiting_phone":
                c.post(f"/api/search/runs/{rb.json()['id']}/phone-done", headers=hb, json={"found": 0})
            time.sleep(0.02)
    la = c.get("/api/search/runs/latest", headers=ha).json()
    assert la["status"] == "done" and la["counts"]["internet_found"] == 2
    assert c.get("/api/search/runs/latest", headers=hb).json()["counts"]["internet_found"] == 0


def test_app_variant_user_isolation(app_client, tmp_path, monkeypatch):
    from app.config import settings
    a, b = _two_users(app_client)
    apk = tmp_path / "apk"
    apk.mkdir()
    (apk / "latest.json").write_text(json.dumps({"version": "1.0.0", "apk_url": "/i/a.apk",
                                                 "notify": {"version": "1.0.1", "apk_url": "/i/n.apk"}}))
    monkeypatch.setattr(settings, "APK_DIR", str(apk))
    assert app_client.put("/api/settings", json={"app_variant": "notify"}, headers=_h(a["token"])).status_code == 200
    assert app_client.get("/api/app/version", headers=_h(a["token"])).json()["version"] == "1.0.1"
    assert app_client.get("/api/app/version", headers=_h(b["token"])).json()["version"] == "1.0.0"
    assert app_client.get("/api/settings", headers=_h(b["token"])).json()["app_variant"] == "standard"


def test_fit_sort_and_eval_stats_isolated(app_client, multiuser):
    import asyncio

    from app.api.deps import get_job_store

    c = app_client
    a, b = _two_users(c)
    ha, hb = _h(a["token"]), _h(b["token"])
    r = c.post("/api/jobs/manual", headers=ha, json={
        "text": "Backend Developer ilanı. Python ve FastAPI ile servis geliştirme. " * 3,
        "title": "Backend Developer", "url": JOB_URL, "company": "Örnek Yazılım", "location": "Ankara"})
    jid = r.json()["id"]
    with tenancy.use_user(a["user"]["id"]):
        store = get_job_store()
        asyncio.run(store.update(jid, {"ai_eval": {"score": 55, "decision": "maybe", "reasons": []}}))
    assert c.get("/api/jobs/eval-stats", headers=ha).json() == {
        "outdated_evals": 1, "evaluated": 0, "unevaluated": 0, "evaluating": False}
    assert c.get("/api/jobs/eval-stats", headers=hb).json() == {
        "outdated_evals": 0, "evaluated": 0, "unevaluated": 0, "evaluating": False}
    assert c.get("/api/jobs/?sort=fit", headers=ha).json()["jobs"][0]["id"] == jid
    assert c.get("/api/jobs/?sort=fit", headers=hb).json()["total"] == 0
    r = c.post("/api/jobs/evaluate", headers=hb, json={"outdated": True})
    assert r.status_code == 200 and r.json()["remaining_outdated"] == 0 and r.json()["evaluated"] == 0
    assert c.get("/api/jobs/?sort=bogus", headers=ha).status_code == 422
