"""Faz B1: giriş kontrolü (yeniden deneme, last_check), status ucu, 409 kuralı, telefon toplayıcı uçları."""
import asyncio

import pytest

from tests.test_live_login import FakeCtx, FakePage, SECRET, _ck, _fake_session, client  # noqa: F401
from tests.test_tenancy import (_h, _two_users, app_client, multiuser)  # noqa: F401


@pytest.fixture(autouse=True)
def _linkedin_as_server_site(request):
    """Bu dosyadaki mekanizma testleri LinkedIn'i sunucu sitesi olarak kullanır (eski düzen)."""
    if request.node.name in ['test_sites_contract_fields', 'test_ingest_validation_dedup_and_isolation', 'test_phone_sources_shape']:
        yield
        return
    request.getfixturevalue("server_linkedin")
    yield


@pytest.fixture(autouse=True)
def _restore_portability():
    from app.platform import portability

    saved = dict(portability._sections)
    yield
    portability._sections.clear()
    portability._sections.update(saved)


@pytest.fixture(autouse=True)
def _no_check_cache(monkeypatch):
    from app.live import cookies as ck

    monkeypatch.setattr(ck, "CACHE_SECONDS", {})
    monkeypatch.setattr(ck, "DEFAULT_CACHE_SECONDS", 0)


class FlakyCtx(FakeCtx):
    """İlk `fails` açılışta Playwright hatası fırlatır."""

    def __init__(self, fails, **kw):
        super().__init__(**kw)
        self.fails, self.opened = fails, 0

    async def new_page(self):
        self.opened += 1
        if self.opened <= self.fails:
            raise RuntimeError(f"Target closed li_at={SECRET}")
        return await super().new_page()


class StatusCtx(FakeCtx):
    def __init__(self, statuses):
        super().__init__()
        self.statuses, self.opened = list(statuses), 0

    async def new_page(self):
        self.opened += 1
        return FakePage(self.final, self.statuses.pop(0) if self.statuses else 200)


def test_retry_once_on_transient_error(client, monkeypatch, caplog):
    import app.automation.browser as b

    ctx = FlakyCtx(1)
    monkeypatch.setattr(b, "browser_session", _fake_session(ctx))
    r = client.post("/api/live/sites/linkedin/check", headers=client.h)
    assert r.json() == {"site": "linkedin", "logged_in": True, "reason": "verified", "cached": False}
    assert ctx.opened == 2
    ctx2 = FlakyCtx(5)
    monkeypatch.setattr(b, "browser_session", _fake_session(ctx2))
    caplog.set_level("INFO")
    r = client.post("/api/live/sites/linkedin/check", headers=client.h)
    assert r.json()["logged_in"] is None and r.json()["reason"] == "error" and ctx2.opened == 2
    assert "RuntimeError" in caplog.text and "Target closed" in caplog.text and SECRET not in caplog.text


def test_retry_on_5xx_but_not_on_403_or_login(client, monkeypatch):
    import app.automation.browser as b

    ctx = StatusCtx([503, 200])
    monkeypatch.setattr(b, "browser_session", _fake_session(ctx))
    assert client.post("/api/live/sites/linkedin/check", headers=client.h).json()["reason"] == "verified"
    assert ctx.opened == 2
    ctx = StatusCtx([403])
    monkeypatch.setattr(b, "browser_session", _fake_session(ctx))
    assert client.post("/api/live/sites/linkedin/check", headers=client.h).json()["reason"] == "blocked"
    assert ctx.opened == 1
    ctx = FakeCtx("https://www.youthall.com/login")
    monkeypatch.setattr(b, "browser_session", _fake_session(ctx))
    r = client.post("/api/live/sites/youthall/check", headers=client.h).json()
    assert r["logged_in"] is False and r["reason"] == "not_logged_in"


def test_last_check_saved_and_status_opens_no_browser(client, monkeypatch):
    import app.automation.browser as b

    def boom(*a, **k):
        raise AssertionError("status tarayıcı açmamalı")

    monkeypatch.setattr(b, "browser_session", boom)
    r = client.get("/api/live/sites/status", headers=client.h)
    assert r.status_code == 200
    by = {x["site"]: x for x in r.json()}
    assert set(by) == {"linkedin", "indeed", "kariyernet", "youthall", "secretcv",
                       "techcareer", "toptalent", "anbeankampus"}
    assert all(x["last_check"] is None and x["cookies_present"] is False for x in by.values())
    monkeypatch.setattr(b, "browser_session", _fake_session(FakeCtx()))
    client.post("/api/live/cookies", json={"site": "linkedin", "cookies": [_ck()]}, headers=client.h)
    monkeypatch.setattr(b, "browser_session", boom)
    by = {x["site"]: x for x in client.get("/api/live/sites/status", headers=client.h).json()}
    lc = by["linkedin"]["last_check"]
    assert by["linkedin"]["cookies_present"] is True
    assert lc["logged_in"] is True and lc["reason"] == "verified" and lc["at"]
    assert SECRET not in client.get("/api/live/sites/status", headers=client.h).text
    assert client.get("/api/live/sites/status").status_code == 401


def test_check_409_for_phone_sites_and_none(client, monkeypatch):
    import app.automation.browser as b

    monkeypatch.setattr(b, "browser_session", lambda *a, **k: (_ for _ in ()).throw(AssertionError("açılmamalı")))
    r = client.post("/api/live/sites/indeed/check", headers=client.h)
    assert r.status_code == 409 and "telefon" in r.json()["detail"]
    assert client.post("/api/live/sites/yok/check", headers=client.h).status_code == 404
    r = client.post("/api/live/sites/kariyernet/check", headers=client.h)
    assert r.status_code == 200 and r.json() == {"site": "kariyernet", "logged_in": None, "reason": "no_check", "cached": False}
    assert client.post("/api/live/sites/linkedin/check").status_code == 401


def test_sites_contract_fields(client):
    by = {s["site"]: s for s in client.get("/api/live/sites", headers=client.h).json()}
    for n in ("indeed", "linkedin"):
        assert (by[n]["server_reachable"], by[n]["phone_collect"], by[n]["check"]) == (False, True, "phone")
    for n in ("youthall", "kariyernet", "secretcv"):
        assert by[n]["server_reachable"] is True and by[n]["phone_collect"] is False
    assert by["youthall"]["check"] == "server"
    assert by["secretcv"]["login_url"].startswith("https://www.secretcv.com/")


def _job(i, **kw):
    d = {"external_id": f"jk{i}", "title": f"Backend Developer {i}", "company": "Örnek AŞ",
         "location": "İstanbul", "url": f"https://tr.indeed.com/viewjob?jk=jk{i}",
         "description": "Python ve Spring bilen backend geliştirici aranıyor."}
    d.update(kw)
    return d


def test_ingest_validation_dedup_and_isolation(app_client, multiuser):
    c = app_client
    a, b = _two_users(c)
    ha, hb = _h(a["token"]), _h(b["token"])
    post = lambda h, body: c.post("/api/jobs/ingest", json=body, headers=h)
    assert post(ha, {"site": "kariyernet", "jobs": [_job(1)]}).status_code == 400
    # linkedin kabul edilir ama Indeed adresli ilan alan adı tutmadığı için atlanır
    assert post(ha, {"site": "linkedin", "jobs": [_job(1)]}).json()["skipped"] == 1
    assert post(ha, {"site": "yok", "jobs": []}).status_code == 400
    assert post(ha, {"site": "indeed", "jobs": [_job(i) for i in range(201)]}).status_code == 422
    assert post(ha, {"site": "indeed", "jobs": [_job(1, title="x" * 301)]}).status_code == 422
    assert c.post("/api/jobs/ingest", json={"site": "indeed", "jobs": []}).status_code == 401
    body = {"site": "indeed", "jobs": [_job(1), _job(2), _job(1), _job(3, url="https://evil.example.com/x"),
                                       _job(4, url="http://tr.indeed.com/viewjob?jk=4")]}
    r = post(ha, body)
    assert r.status_code == 200 and r.json() == {"received": 5, "created": 2, "updated": 0, "skipped": 3}
    r = post(ha, {"site": "indeed", "jobs": [_job(1, title="Backend Developer Yeni"), _job(5)]})
    assert r.json() == {"received": 2, "created": 1, "updated": 1, "skipped": 0}
    jobs = c.get("/api/jobs/?source=indeed_phone", headers=ha).json()
    items = jobs["jobs"] if isinstance(jobs, dict) and "jobs" in jobs else jobs
    assert len(items) == 3 and {j["source"] for j in items} == {"indeed_phone"}
    assert "Backend Developer Yeni" in {j["title"] for j in items}
    jb = c.get("/api/jobs/?source=indeed_phone", headers=hb).json()
    assert (jb["total"] if isinstance(jb, dict) and "total" in jb else len(jb)) == 0
    assert "jk1" not in c.get("/api/jobs/", headers=hb).text


def test_phone_sources_shape(app_client, multiuser):
    c = app_client
    a, b = _two_users(c)
    ha = _h(a["token"])
    assert c.get("/api/jobs/phone-sources", headers=ha).json() == []  # çalışma yok: toplama yok
    rid = _waiting_run(a["user"]["id"])
    r = c.get("/api/jobs/phone-sources", headers=ha)
    assert r.status_code == 200
    data = r.json()
    assert data[0]["run_id"] == rid
    assert len(data) == 1 and data[0]["site"] == "indeed" and data[0]["max_per_url"] == 30
    assert data[0]["urls"] and all(u.startswith("https://tr.indeed.com/jobs?q=") for u in data[0]["urls"])
    assert c.put("/api/jobs/sources/indeed", json={"queries": []}, headers=ha).status_code == 200
    assert c.get("/api/jobs/phone-sources", headers=ha).json() == []
    assert c.get("/api/jobs/phone-sources").status_code == 401


class _NeverDone:
    def done(self):
        return False


def _waiting_run(uid):
    """Kullanıcı için telefonu bekleyen arama çalışması (phone-sources yalnız bu varken dolu)."""
    from app.platform import tenancy as _t
    from app.search import runs

    with _t.use_user(uid):
        r = runs.create()
        runs._update(r["id"], status="waiting_phone", phase="internet")
        runs._live[runs._key(r["id"])] = _NeverDone()
        return r["id"]
