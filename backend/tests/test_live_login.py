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


@pytest.fixture
def client(tmp_path, monkeypatch):
    from app.apply import routes
    from app.config import settings
    from app.live import sessions

    monkeypatch.setenv("TPH_MASTER_KEY", "test-key")
    monkeypatch.setenv("TPH_SETUP_CODE", "KOD123")
    set_db_path(str(tmp_path / "t.db"))
    secrets_mod.reset_secret_store()
    monkeypatch.setattr(settings, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(settings, "AUTH_REQUIRED", True)
    monkeypatch.setattr(settings, "BROWSER_PROFILE_DIR", str(tmp_path / "profile"))
    monkeypatch.setattr(sessions, "HEADLESS", True)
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
    assert {s["site"] for s in data} == {"linkedin", "indeed", "kariyernet", "youthall", "secretcv"}
    for s in data:
        assert set(s) == {"site", "label", "login_url", "cookie_urls", "remote_login", "note",
                         "server_reachable", "phone_collect", "check"}
        assert s["login_url"].startswith("https://") and s["cookie_urls"]
    by = {s["site"]: s for s in data}
    assert by["indeed"]["remote_login"] is False and "telefondan yap" in by["indeed"]["note"]
    assert by["linkedin"]["remote_login"] is True and by["linkedin"]["note"] == ""
    assert next(s for s in data if s["site"] == "linkedin")["login_url"] == "https://www.linkedin.com/login"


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


def test_popup_follow_and_return():
    from app.live.sessions import LiveSession
    import app.live.sessions as sm

    async def go():
        sm.HEADLESS = True
        s = LiveSession("login", (FIX / "popup.html").as_uri())
        import app.config as cfg
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            old = cfg.settings.BROWSER_PROFILE_DIR
            cfg.settings.BROWSER_PROFILE_DIR = d
            try:
                await s.start()
                for _ in range(50):
                    if s.state == "waiting_user":
                        break
                    await asyncio.sleep(0.2)
                first = s.page
                await first.click("#b")
                for _ in range(50):
                    if s.page is not first:
                        break
                    await asyncio.sleep(0.2)
                assert s.page is not first and "child.html" in (s.page.url or "") or s.page is not first
                popup = s.page
                await popup.wait_for_load_state()
                assert "child.html" in popup.url
                await popup.close()
                for _ in range(50):
                    if s.page is first:
                        break
                    await asyncio.sleep(0.2)
                assert s.page is first
            finally:
                await s.close()
                cfg.settings.BROWSER_PROFILE_DIR = old
    asyncio.run(go())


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


def test_login_indeed_rejected_400(client):
    r = client.post("/api/live/login", json={"site": "indeed"}, headers=client.h)
    assert r.status_code == 400 and "telefondan yap" in r.json()["detail"]


class FakeLive:
    def __init__(self, kind):
        import asyncio as aio
        self.kind, self._closed, self.closed_calls = kind, aio.Event(), 0
        self.owner = 1  # tek kullanıcılı (LEGACY) bağlamın kullanıcısı

    async def close(self):
        self.closed_calls += 1
        self._closed.set()


def test_cookies_close_login_sessions_but_409_for_apply(client, monkeypatch):
    import app.automation.browser as b
    from app.live.sessions import manager

    monkeypatch.setattr(b, "browser_session", _fake_session(FakeCtx()))
    login, apply_ = FakeLive("login"), FakeLive("fill")
    monkeypatch.setattr(manager, "sessions", {"a": login})
    r = client.post("/api/live/cookies", json={"site": "linkedin", "cookies": [_ck()]}, headers=client.h)
    assert r.status_code == 200 and login.closed_calls == 1
    monkeypatch.setattr(manager, "sessions", {"a": FakeLive("login"), "b": apply_})
    r = client.post("/api/live/cookies", json={"site": "linkedin", "cookies": [_ck()]}, headers=client.h)
    assert r.status_code == 409 and r.json()["detail"] == "Açık bir başvuru oturumu var"
    assert apply_.closed_calls == 0
    r = client.post("/api/live/login", json={"site": "linkedin"}, headers=client.h)
    assert r.status_code == 409 and r.json()["detail"] == "Açık bir başvuru oturumu var"
    assert apply_.closed_calls == 0


def test_idle_seconds_login_shorter(monkeypatch):
    from app.live import sessions

    assert sessions.idle_seconds("login") == 180 and sessions.idle_seconds("fill") == 900
    from app.platform import settings as st
    monkeypatch.setattr(st, "get_setting", lambda k, d=None: {"live_login_idle_minutes": 1}.get(k, d))
    assert sessions.idle_seconds("login") == 60 and sessions.idle_seconds("fill") == 900
