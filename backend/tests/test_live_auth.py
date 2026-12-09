"""Kalkan uçlar (canlı ekran, uzaktan giriş, sunucuda doldurma): 410 ve yetki kontrolü."""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.platform import auth
from app.platform import secrets as secrets_mod
from app.platform.db import set_db_path

GONE = {"detail": "Bu özellik kalktı. Uygulamayı güncelle."}


@pytest.fixture
def client(tmp_path, monkeypatch):
    from app.apply import routes
    from app.config import settings

    monkeypatch.setenv("TPH_MASTER_KEY", "test-key")
    monkeypatch.setenv("TPH_SETUP_CODE", "KOD123")
    set_db_path(str(tmp_path / "t.db"))
    secrets_mod.reset_secret_store()
    monkeypatch.setattr(settings, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(settings, "AUTH_REQUIRED", True)
    auth.reset_rate_limit()
    app = FastAPI()
    auth.install_auth(app, required=lambda: settings.AUTH_REQUIRED)
    app.include_router(auth.router, prefix="/api/auth")
    routes.include(app)
    with TestClient(app) as c:
        token = c.post("/api/auth/setup", json={"password": "gizli-parola", "setup_code": "KOD123"}).json()["token"]
        c.h = {"Authorization": f"Bearer {token}"}
        yield c
    set_db_path(None)
    secrets_mod.reset_secret_store()


CALLS = [("get", "/api/live/sessions", None), ("post", "/api/live/login", {"site": "linkedin"}),
         ("get", "/api/live/abc", None), ("delete", "/api/live/abc", None),
         ("post", "/api/packets/p1/fill", {})]


@pytest.mark.parametrize("method,url,body", CALLS)
def test_removed_endpoints_return_410(client, method, url, body):
    kw = {"json": body} if body is not None else {}
    assert getattr(client, method)(url, **kw).status_code == 401  # yetkisiz önce 401
    r = getattr(client, method)(url, headers=client.h, **kw)
    assert r.status_code == 410 and r.json() == GONE


def test_live_ws_removed_and_kept_endpoints(client):
    from starlette.websockets import WebSocketDisconnect

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(f"/api/live/abc?token={client.h['Authorization'][7:]}") as ws:
            ws.receive_text()
    assert client.get("/api/live/sites", headers=client.h).status_code == 200
    assert client.get("/api/live/sites/status", headers=client.h).status_code == 200
