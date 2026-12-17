"""E-posta taslağını doğallaştırma (POST /api/queue/{id}/humanize). Sağlayıcı sahte; kişi sahte
(Deniz Yılmaz, deniz@example.com). Hiçbir şey gönderilmez."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.ai import humanize
from app.ai.providers.base import ProviderError, ProviderNotConfigured
from app.outreach import routes, store
from app.platform.db import set_db_path

LIFE = ("# Deniz Yılmaz\n\nBilgisayar mühendisliği mezunu. Python ve FastAPI ile REST servisleri "
        "geliştirdim. Gönüllü Kod Kulübü, 2021.")
SIGN = "\n\nSaygılarımla,\nDeniz Yılmaz\ndeniz@example.com"
BODY = ("Merhaba Yusuf Bey,\n\nPython ve FastAPI ile REST servisleri geliştirdim. Ekibinize katılmak "
        "için çok heyecan duyuyorum ve bu alanda tutkuluyum. Uygun olursanız kısa bir görüşme "
        "yapabiliriz." + SIGN)
NATURAL = ("Merhaba Yusuf Bey,\n\nPython ve FastAPI ile REST servisleri geliştirdim. Ekibinizde bu "
           "tür işlere katkı vermek isterim. Uygunsanız kısa bir görüşme yapabiliriz.")


@pytest.fixture
def env(tmp_path, monkeypatch):
    from app.knowledge import store as kstore

    set_db_path(str(tmp_path / "t.db"))
    store.init()
    kstore.init()
    kstore.add_document("hayat.md", LIFE.encode())
    calls: list[dict] = []
    reply = {"body": NATURAL, "changes": ["Abartılı ifadeler sadeleşti."]}

    async def fake_run(task, system, prompt, schema, **kw):
        calls.append({"task": task, "system": system, "prompt": prompt, **kw})
        if isinstance(reply.get("raise"), Exception):
            raise reply["raise"]
        return dict(reply)

    monkeypatch.setattr(humanize, "_run", fake_run)
    monkeypatch.setattr(humanize, "_signer", lambda: "Deniz Yılmaz")
    app = FastAPI()
    app.include_router(routes.router, prefix="/api")
    iid = store.create_item({"type": "email", "company": "Örnek Yazılım", "company_key": "ornek",
                             "to_addr": "ik@ornek.example.com", "subject": "Backend", "body": BODY,
                             "dedupe_key": "h1", "lang": "tr"})
    yield type("E", (), {"client": TestClient(app), "calls": calls, "reply": reply, "id": iid})
    set_db_path(None)


def test_preview_keeps_signature_and_does_not_save(env):
    r = env.client.post(f"/api/queue/{env.id}/humanize", json={})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["ok"] and out["applied"] is False and out["original"] == BODY
    assert out["body"] == NATURAL + SIGN  # imza özgün hâliyle geri eklendi
    assert out["changes"] == ["Abartılı ifadeler sadeleşti."] and out["dropped"] == []
    assert store.get(env.id)["body"] == BODY  # önizleme kaydetmez
    (call,) = env.calls
    assert call["task"] == "outreach" and call["lang"] == "tr"
    assert "deniz@example.com" not in call["prompt"]  # imza sağlayıcıya gitmez
    assert "Olguları aynen koru" in call["system"]


def test_invented_fact_is_dropped(env):
    env.reply["body"] = NATURAL + " Daha önce Google'da 3 yıl çalıştım."
    out = env.client.post(f"/api/queue/{env.id}/humanize").json()
    assert "Google" not in out["body"]
    assert any("Google" in d["metin"] for d in out["dropped"])


def test_apply_saves_draft_only(env):
    out = env.client.post(f"/api/queue/{env.id}/humanize", json={"apply": True}).json()
    assert out["applied"] is True
    item = store.get(env.id)
    assert item["body"] == NATURAL + SIGN and item["status"] == "draft"


@pytest.mark.parametrize("reply,code,text", [
    ({"raise": ProviderNotConfigured("'outreach' görevi için yapay zeka sağlayıcısı atanmamış. "
                                     "Ayarlar > Sağlayıcılar bölümünden ekleyin.")}, 409, "Sağlayıcılar"),
    ({"raise": ProviderNotConfigured("")}, 409, "Sağlayıcılar"),
    ({"raise": ProviderError("zaman aşımı")}, 502, "hata verdi"),
    ({"body": "Merhaba.", "changes": []}, 409, "uzunluğu"),
    ({"body": "", "changes": []}, 409, "boş"),
])
def test_errors_leave_draft_unchanged(env, reply, code, text):
    env.reply.clear()
    env.reply.update(reply)
    r = env.client.post(f"/api/queue/{env.id}/humanize", json={"apply": True})
    assert r.status_code == code and text in r.json()["detail"], r.text
    assert store.get(env.id)["body"] == BODY


def test_only_editable_email_drafts(env):
    assert env.client.post("/api/queue/999/humanize").status_code == 404
    inv = store.create_item({"type": "linkedin_invite", "company": "F", "profile_url": "https://www.linkedin.com/in/x/",
                             "body": "Merhaba, bağlantı kurmak isterim.", "dedupe_key": "h2"})
    assert env.client.post(f"/api/queue/{inv}/humanize").status_code == 409
    assert store.transition(env.id, "draft", "approved")
    r = env.client.post(f"/api/queue/{env.id}/humanize")
    assert r.status_code == 409 and env.calls == []


def test_claude_can_use_it_through_app_api():
    from app.mcp import app_api

    assert app_api.blocked("POST", "/api/queue/5/humanize") is None
    assert app_api.blocked("POST", "/api/queue/approve")
