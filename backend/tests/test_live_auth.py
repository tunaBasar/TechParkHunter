"""Canlı oturum uçlarının yetki kontrolü, WS kapanış kodları ve gezinme tuşları."""
import asyncio
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.platform import auth
from app.platform import secrets as secrets_mod
from app.platform.db import set_db_path

FIX = Path(__file__).parent / "fixtures" / "apply" / "single_page.html"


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
    monkeypatch.setitem(sessions.LOGIN_URLS, "linkedin", FIX.as_uri())  # gerçek siteye gidilmez
    auth.reset_rate_limit()
    app = FastAPI()
    auth.install_auth(app, required=lambda: settings.AUTH_REQUIRED)
    app.include_router(auth.router, prefix="/api/auth")
    routes.include(app)
    with TestClient(app) as c:
        token = c.post("/api/auth/setup", json={"password": "gizli-parola", "setup_code": "KOD123"}).json()["token"]
        c.token = token
        c.h = {"Authorization": f"Bearer {token}"}
        yield c
        for s in c.get("/api/live/sessions", headers=c.h).json():
            c.delete(f"/api/live/{s['id']}", headers=c.h)
    set_db_path(None)
    secrets_mod.reset_secret_store()


def _close_code(client, url):
    with pytest.raises(WebSocketDisconnect) as ei:
        with client.websocket_connect(url) as ws:
            ws.receive_text()
    return ei.value.code


def test_live_http_requires_token(client):
    assert client.get("/api/live/sessions").status_code == 401
    assert client.post("/api/live/login", json={"site": "linkedin"}).status_code == 401
    assert client.get("/api/live/yok").status_code == 401
    assert client.delete("/api/live/yok").status_code == 401
    bad = {"Authorization": "Bearer yanlis"}
    assert client.get("/api/live/sessions", headers=bad).status_code == 401
    # geçerli token
    assert client.get("/api/live/sessions", headers=client.h).status_code == 200
    assert client.get("/api/live/yok", headers=client.h).status_code == 404
    assert client.delete("/api/live/yok", headers=client.h).status_code == 404


def test_live_ws_close_codes_and_login_session(client):
    assert _close_code(client, "/api/live/yok") == 4401
    assert _close_code(client, "/api/live/yok?token=yanlis") == 4401
    assert _close_code(client, f"/api/live/yok?token={client.token}") == 4404

    r = client.post("/api/live/login", json={"site": "linkedin"}, headers=client.h)
    assert r.status_code == 200, r.text
    sid = r.json()["session_id"]
    info = client.get(f"/api/live/{sid}", headers=client.h).json()
    assert info["kind"] == "login" and info["site"] == "linkedin"
    assert _close_code(client, f"/api/live/{sid}") == 4401
    with client.websocket_connect(f"/api/live/{sid}?token={client.token}") as ws:
        assert ws.receive_json()["type"] == "state"
    assert client.delete(f"/api/live/{sid}", headers=client.h).status_code == 200
    assert _close_code(client, f"/api/live/{sid}?token={client.token}") == 4404


class _FakeCdp:
    def __init__(self):
        self.sent = []

    async def send(self, method, params=None):
        self.sent.append((method, params or {}))


@pytest.mark.parametrize("key,vk", [("ArrowUp", 38), ("ArrowDown", 40), ("ArrowLeft", 37), ("ArrowRight", 39),
                                    ("Home", 36), ("End", 35), ("PageUp", 33), ("PageDown", 34)])
def test_navigation_keys_accepted_without_text(key, vk):
    from app.live.sessions import LiveSession

    s = LiveSession("login", "about:blank")
    s.cdp = _FakeCdp()
    asyncio.run(s.handle_input({"type": "key", "key": key}))
    kinds = [(m, p["type"], p["key"], p["windowsVirtualKeyCode"]) for m, p in s.cdp.sent]
    assert kinds == [("Input.dispatchKeyEvent", "keyDown", key, vk), ("Input.dispatchKeyEvent", "keyUp", key, vk)]
    assert all("text" not in p for _, p in s.cdp.sent)  # metin üretmez, form göndermez


def test_unknown_key_ignored():
    from app.live.sessions import LiveSession

    s = LiveSession("login", "about:blank")
    s.cdp = _FakeCdp()
    asyncio.run(s.handle_input({"type": "key", "key": "F5"}))
    assert s.cdp.sent == []
