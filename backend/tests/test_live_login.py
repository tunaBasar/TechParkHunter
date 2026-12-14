"""Canlı giriş yolu: /sites, /cookies, popup takibi, token maskeleme."""
import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.platform import auth
from app.platform import secrets as secrets_mod
from app.platform.db import set_db_path

FIX = Path(__file__).parent / "fixtures" / "live"
SECRET = "SUPER-SECRET-COOKIE-VALUE"


@pytest.fixture(autouse=True)
def _linkedin_as_server_site(request):
    """Bu dosyadaki mekanizma testleri LinkedIn'i sunucu sitesi olarak kullanır (eski düzen)."""
    if request.node.name in ['test_sites_shape_and_auth']:
        yield
        return
    request.getfixturevalue("server_linkedin")
    yield


@pytest.fixture
def client(tmp_path, monkeypatch):
    from app.apply import routes
    from app.config import settings
    from app.live import runtime

    monkeypatch.setenv("TPH_MASTER_KEY", "test-key")
    monkeypatch.setenv("TPH_SETUP_CODE", "KOD123")
    set_db_path(str(tmp_path / "t.db"))
    secrets_mod.reset_secret_store()
    monkeypatch.setattr(settings, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(settings, "AUTH_REQUIRED", True)
    monkeypatch.setattr(settings, "BROWSER_PROFILE_DIR", str(tmp_path / "profile"))
    monkeypatch.setattr(runtime, "HEADLESS", True)
    auth.reset_rate_limit()
    app = FastAPI()
    auth.install_auth(app, required=lambda: settings.AUTH_REQUIRED)
    app.include_router(auth.router, prefix="/api/auth")
    routes.include(app)
    with TestClient(app) as c:
        tok = c.post("/api/auth/setup", json={"password": "gizli-parola", "setup_code": "KOD123"}).json()["token"]
        c.h = {"Authorization": f"Bearer {tok}"}
        yield c
    set_db_path(None)
    secrets_mod.reset_secret_store()


class FakePage:
    def __init__(self, final, status=200, title=""):
        self.url, self._final, self._status, self._title = "about:blank", final, status, title

    async def goto(self, url, **kw):
        self.url = self._final
        return type("R", (), {"status": self._status})()

    async def title(self):
        return self._title

    async def close(self):
        pass


class FakeCtx:
    def __init__(self, final="https://www.linkedin.com/feed/", status=200, title=""):
        self.added, self.final, self.status, self.title = [], final, status, title

    async def new_page(self):
        return FakePage(self.final, self.status, self.title)

    async def add_cookies(self, cookies):
        self.added.append(cookies)


def _fake_session(ctx, busy=False):
    from app.automation.browser import BrowserBusy

    @asynccontextmanager
    async def sess(headless=None, *, lock_timeout=0):
        if busy:
            raise BrowserBusy("x")
        yield ctx
    return sess


def _ck(url="https://www.linkedin.com", **kw):
    return {"name": "li_at", "value": SECRET, "url": url, **kw}


def test_sites_shape_and_auth(client):
    assert client.get("/api/live/sites").status_code == 401
    r = client.get("/api/live/sites", headers=client.h)
    assert r.status_code == 200
    data = r.json()
    assert {s["site"] for s in data} == {"linkedin", "indeed", "kariyernet", "youthall", "secretcv",
                                     "techcareer", "toptalent", "anbeankampus"}
    for s in data:
        assert set(s) == {"site", "label", "login_url", "cookie_urls", "remote_login", "note",
                         "server_reachable", "phone_collect", "check", "store_cookies",
                         "member_url", "marker_check", "session_cookies"}
        assert s["login_url"].startswith("https://") and s["cookie_urls"]
    by = {s["site"]: s for s in data}
    assert by["indeed"]["remote_login"] is False and "telefondan yap" in by["indeed"]["note"]
    assert by["youthall"]["remote_login"] is True and by["youthall"]["note"] == ""
    assert by["linkedin"]["note"]  # yalnız telefon açıklaması
    assert next(s for s in data if s["site"] == "linkedin")["login_url"] == "https://www.linkedin.com/login"
    # Genç yetenek siteleri: giriş telefonda, sunucuya çerez yok, sunucu kontrolü yok.
    for name, url in (("techcareer", "https://www.techcareer.net/auth/sign-in"),
                      ("toptalent", "https://toptalent.co/"), ("anbeankampus", "https://anbeankampus.co/giris")):
        assert by[name]["login_url"] == url
        assert by[name]["check"] == "phone" and by[name]["store_cookies"] is False
        assert by[name]["phone_collect"] is False
    assert by["youthall"]["store_cookies"] is True
    # Oturum yalnız olumlu kanıtla: üye sayfası doğrulanmayan sitede member_url yok.
    assert by["toptalent"]["member_url"] == "https://toptalent.co/basvurularim"
    assert by["linkedin"]["member_url"] == "https://www.linkedin.com/feed/"
    assert by["linkedin"]["session_cookies"] == ["li_at"]
    assert by["kariyernet"]["member_url"] is None
    mc = by["kariyernet"]["marker_check"]
    assert mc["url"] == "https://www.kariyer.net/" and mc["logged_out"] and mc["logged_in"]
    assert all(by[n]["marker_check"] is None for n in by if n != "kariyernet")
    assert by["secretcv"]["member_url"] == "https://www.secretcv.com/kariyer-yolu/profil"
    assert by["techcareer"]["member_url"] == "https://www.techcareer.net/account/applications/jobs"
    assert by["anbeankampus"]["member_url"] == "https://anbeankampus.co/ucretsiz-cv-indir/"
    for name in ("kariyernet", "secretcv", "techcareer", "anbeankampus"):
        assert by[name]["session_cookies"] == []
    for s in data:
        assert s["member_url"] != s["login_url"]


def test_phone_only_sites_reject_cookies_and_server_check(client):
    for site in ("techcareer", "toptalent", "anbeankampus"):
        r = client.post("/api/live/cookies", headers=client.h,
                        json={"site": site, "cookies": [{"name": "sid", "value": "x", "url": "https://example.com"}]})
        assert r.status_code == 200 and r.json()["stored"] is False and r.json()["added"] == 0
        assert client.post(f"/api/live/sites/{site}/check", headers=client.h).status_code == 409
    st = {s["site"]: s for s in client.get("/api/live/sites/status", headers=client.h).json()}
    assert st["techcareer"]["cookies_present"] is False and st["techcareer"]["last_check"] is None


def test_cookies_requires_auth(client):
    assert client.post("/api/live/cookies", json={"site": "linkedin", "cookies": [_ck()]}).status_code == 401


def test_cookies_validation(client):
    post = lambda b: client.post("/api/live/cookies", json=b, headers=client.h)
    assert post({"site": "yok", "cookies": [_ck()]}).status_code == 400
    assert post({"site": "linkedin", "cookies": []}).status_code == 400
    assert post({"site": "linkedin", "cookies": [_ck("https://evil.example.com")]}).status_code == 400
    assert post({"site": "linkedin", "cookies": [_ck("http://www.linkedin.com")]}).status_code == 400
    assert post({"site": "linkedin", "cookies": [{"name": "a", "value": "x" * 9000, "url": "https://www.linkedin.com"}]}).status_code in (400, 422)


def test_cookies_busy_409(client, monkeypatch):
    import app.automation.browser as b

    monkeypatch.setattr(b, "browser_session", _fake_session(None, busy=True))
    r = client.post("/api/live/cookies", json={"site": "linkedin", "cookies": [_ck()]}, headers=client.h)
    assert r.status_code == 409 and "meşgul" in r.json()["detail"]


def test_cookies_added_with_url_and_no_value_leak(client, monkeypatch, caplog):
    import app.automation.browser as b

    ctx = FakeCtx()
    monkeypatch.setattr(b, "browser_session", _fake_session(ctx))
    caplog.set_level(logging.DEBUG)
    body = {"site": "linkedin", "user_agent": "UA",
            "cookies": [_ck(), _ck("https://evil.example.com"), {"name": "JSESSIONID", "value": "v2", "url": "https://www.linkedin.com/"}]}
    r = client.post("/api/live/cookies", json=body, headers=client.h)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["ok"] and j["site"] == "linkedin" and j["added"] == 2 and j["logged_in"] is True
    assert [[{k: v for k, v in c.items() if k != "expires"} for c in batch] for batch in ctx.added] == [[{"name": "li_at", "value": SECRET, "url": "https://www.linkedin.com"},
                          {"name": "JSESSIONID", "value": "v2", "url": "https://www.linkedin.com"}]]
    assert all(c["expires"] > 0 for c in ctx.added[0])
    assert SECRET not in r.text and SECRET not in caplog.text


def test_logged_in_false_on_login_redirect(client, monkeypatch):
    import app.automation.browser as b

    monkeypatch.setattr(b, "browser_session", _fake_session(FakeCtx("https://www.linkedin.com/login?x=1")))
    r = client.post("/api/live/cookies", json={"site": "linkedin", "cookies": [_ck()]}, headers=client.h)
    assert r.json()["logged_in"] is False


def test_logged_in_null_when_unchecked(client, monkeypatch):
    import app.automation.browser as b

    monkeypatch.setattr(b, "browser_session", _fake_session(FakeCtx()))
    r = client.post("/api/live/cookies", json={"site": "kariyernet", "cookies": [_ck("https://www.kariyer.net")]}, headers=client.h)
    assert r.json()["logged_in"] is None


def test_token_masking(caplog):
    from app.live.logmask import TokenMaskFilter, mask

    assert mask("GET /a?token=eyJ.a.b&x=1 HTTP/1.1") == "GET /a?token=***&x=1 HTTP/1.1"
    assert "eyJ" not in mask("GET /api/live/abc?token=eyJ.a.b&x=1") and "x=1" in mask("/a?token=zzz&x=1")
    from app.live.logmask import install

    install()
    caplog.set_level(logging.INFO, logger="uvicorn.access")
    rec = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "WebSocket %s" [accepted]',
                            ("1.2.3.4", "/api/live/abc?token=SECRETTOKEN"), None)
    f = TokenMaskFilter()
    f.filter(rec)
    assert "SECRETTOKEN" not in rec.getMessage() and "token=***" in rec.getMessage()
    assert any(isinstance(x, TokenMaskFilter) for x in logging.getLogger("uvicorn.access").filters)




def test_cookies_reason_values(client, monkeypatch):
    import app.automation.browser as b

    def post(ctx, site="linkedin", url="https://www.linkedin.com"):
        monkeypatch.setattr(b, "browser_session", _fake_session(ctx))
        return client.post("/api/live/cookies", json={"site": site, "cookies": [_ck(url)]}, headers=client.h).json()

    assert post(FakeCtx())["reason"] == "verified"
    r = post(FakeCtx("https://www.linkedin.com/login"))
    assert r["reason"] == "not_logged_in" and r["logged_in"] is False
    assert post(FakeCtx(status=403))["reason"] == "blocked"
    assert post(FakeCtx(title="Bir dakika lütfen…"))["reason"] == "blocked"
    assert post(FakeCtx(title="Security Check"))["reason"] == "blocked"
    r = post(FakeCtx(), "kariyernet", "https://www.kariyer.net")
    assert r["reason"] == "no_check" and r["logged_in"] is None
    r = post(FakeCtx("https://www.youthall.com/login"), "youthall", "https://www.youthall.com")
    assert r["reason"] == "not_logged_in"






