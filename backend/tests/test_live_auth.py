"""Silinen uçlar (canlı ekran, uzaktan giriş, sunucuda doldurma) artık yok."""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.platform import local
from app.platform import secrets as secrets_mod
from app.platform.db import set_db_path



@pytest.fixture
def client(tmp_path, monkeypatch):
    from app.apply import routes
    from app.config import settings

    monkeypatch.setenv("TPH_MASTER_KEY", "test-key")
    set_db_path(str(tmp_path / "t.db"))
    secrets_mod.reset_secret_store()
    monkeypatch.setattr(settings, "DATA_DIR", str(tmp_path))
    app = FastAPI()
    local.install(app, set())
    routes.include(app)
    with TestClient(app) as c:
        c.h = {}
        yield c
    set_db_path(None)
    secrets_mod.reset_secret_store()


CALLS = [("get", "/api/live/sessions", None), ("post", "/api/live/login", {"site": "linkedin"}),
         ("get", "/api/live/abc", None), ("delete", "/api/live/abc", None),
         ("post", "/api/packets/p1/fill", {})]


@pytest.mark.parametrize("method,url,body", CALLS)
def test_removed_endpoints_are_gone(client, method, url, body):
    kw = {"json": body} if body is not None else {}
    r = getattr(client, method)(url, headers=client.h, **kw)
    assert r.status_code in (404, 405)


def test_live_ws_removed_and_kept_endpoints(client):
    from starlette.websockets import WebSocketDisconnect

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/api/live/abc") as ws:
            ws.receive_text()
    # 2026-12-16: kalan /api/live/* uçları da kalktı
    for url in ("/api/live/sites", "/api/live/sites/status", "/api/live/check-log"):
        assert client.get(url, headers=client.h).status_code in (404, 405)
