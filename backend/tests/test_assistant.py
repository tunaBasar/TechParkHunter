"""Uygulama içi asistan. Gerçek sağlayıcı ÇAĞRILMAZ (FakeProvider); kişi sahtedir (Deniz Yılmaz)."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.ai import search_profile
from app.ai.providers import registry as reg_mod
from app.ai.providers.fake import FakeProvider
from app.platform import db as platform_db

SECRET = "sk-test-GIZLI-ASISTAN-998877"
TC = "12345678901"


class FakeSecrets:
    def __init__(self):
        self.d = {}

    def get(self, n):
        return self.d.get(n)

    def set(self, n, v):
        self.d[n] = v

    def delete(self, n):
        self.d.pop(n, None)

    def names(self):
        return sorted(self.d)


class Env:
    def __init__(self):
        self.secrets = FakeSecrets()
        self.providers = []
        self.built = []

    @property
    def calls(self):
        return [c for p in self.providers for c in p.calls]

    def factory(self, rec, secret):
        self.built.append(rec)
        p = FakeProvider("Evet. Gerekçe 1. Gerekçe 2.", secret=secret)
        self.providers.append(p)
        return p


def _use_user(tmp_path, name, monkeypatch):
    d = tmp_path / name
    d.mkdir(exist_ok=True)
    platform_db.set_db_path(str(d / "tph.db"))
    monkeypatch.setattr(platform_db, "default_data_dir", lambda: d / "data")


@pytest.fixture
def env(tmp_path, monkeypatch):
    _use_user(tmp_path, "u1", monkeypatch)
    monkeypatch.setattr(search_profile, "seed_path", lambda: tmp_path / "seed.md")
    from app.ai.style import examples
    monkeypatch.setattr(examples, "examples_dir", lambda: tmp_path / "style_examples")
    e = Env()
    reg_mod.set_registry(reg_mod.ProviderRegistry(secrets=e.secrets))
    reg_mod.set_provider_factory(e.factory)
    yield e
    reg_mod.set_registry(None)
    reg_mod.set_provider_factory(None)
    platform_db.set_db_path(None)


@pytest.fixture
def client(env):
    from app.api.deps import get_job_store
    from app.assistant import routes
    from app.jobs.models import JobStore

    app = FastAPI()
    app.include_router(routes.router, prefix="/api/assistant")
    store = JobStore(platform_db.default_db_path())
    asyncio.run(store.init())
    app.dependency_overrides[get_job_store] = lambda: store
    c = TestClient(app)
    c.store = store
    return c


def add_provider(task="evaluate"):
    reg = reg_mod.get_registry()
    p = reg.add("anthropic", "api_key", "Test", SECRET)
    reg.set_routing({task: p["id"]})
    return p


def seed_job(client):
    from app.jobs.models import JobPosting
    job = JobPosting(source="manual", external_id="j1", url="https://example.com/j1", title="Backend Stajyeri",
                     company="Örnek Yazılım", location="Ankara",
                     description="Python ve FastAPI. İletişim: ik@ornekyazilim.com " + "x" * 5000,
                     ai_eval={"score": 78, "reason": "Python deneyimi uyuyor."})
    asyncio.run(client.store.upsert([job]))
    return job.id


def seed_data():
    from app.outreach import inbox, store
    from app.platform import applications
    from app.platform.db import connect

    applications.init()
    applications.insert_records([{"company": "Kuzey Teknoloji", "position": "Junior Geliştirici",
                                  "applied_at": "2026-12-01", "status": "Başvuruldu",
                                  "notes": f"parola: hunter2 TC {TC}", "source_ref": "t1"}])
    store.init()
    item = store.create_item({"type": "email", "status": "sent", "company": "Güney Yazılım",
                              "to_addr": "ik@guneyyazilim.com", "subject": "Başvuru", "body": "Merhaba"})
    msg = EmailMessage()
    msg["From"] = "ik@guneyyazilim.com"
    msg["Subject"] = "Re: Başvuru"
    msg["Message-ID"] = "<m1@example.com>"
    msg.set_content("Merhaba Deniz, görüşme için ayse@guneyyazilim.com adresine yazabilirsiniz. " + "y" * 400)
    with connect() as c:
        c.execute("INSERT INTO outreach_inbox (message_id, kind, address, item_id, subject, received_at, "
                  "processed_at, snippet) VALUES (?,?,?,?,?,?,?,?)",
                  ("<m1>", "reply", "ik@guneyyazilim.com", item, "Re: Başvuru", "", "2026-12-10T10:00:00",
                   inbox.body_snippet(msg)))


def test_single_call_and_context(env, client):
    add_provider()
    seed_data()
    jid = seed_job(client)
    r = client.post("/api/assistant/messages", json={"job_id": jid, "text": "Bu ilana başvurayım mı?"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["message"]["role"] == "assistant" and body["message"]["text"].startswith("Evet")
    assert set(body["message"]) == {"id", "role", "text", "created_at"}
    assert len(env.calls) == 1
    call = env.calls[0]
    text = call["system"] + call["prompt"]
    assert "Backend Stajyeri" in text and "Örnek Yazılım" in text and "78" in text
    assert "Kuzey Teknoloji" in text and "Güney Yazılım" in text and "görüşme için" in text
    assert "x" * 3001 not in text
    assert "y" * 301 not in text
    for bad in ("ik@guneyyazilim.com", "ayse@guneyyazilim.com", "ik@ornekyazilim.com", SECRET, TC, "hunter2"):
        assert bad not in text
    assert "Evet, Hayır ya da Belki" in call["system"]


def test_last_12_messages(env, client):
    add_provider()
    tid = None
    for i in range(8):
        r = client.post("/api/assistant/messages", json={"thread_id": tid, "text": f"soru-{i:02d}"})
        tid = r.json()["thread_id"]
    prompt = env.calls[-1]["prompt"]
    # 14 kayıtlı mesajdan son 11'i + yeni mesaj = 12
    assert "soru-01" not in prompt and "soru-02" in prompt and "soru-07" in prompt
    assert prompt.count("KULLANICI:") + prompt.count("ASİSTAN:") == 11
    assert len(env.calls) == 8


def test_routing_falls_back_to_evaluate(env, client):
    p = add_provider("evaluate")
    assert reg_mod.get_registry().routing()["assistant"] is None
    r = client.post("/api/assistant/messages", json={"text": "Merhaba"})
    assert r.status_code == 200
    assert env.built[-1]["id"] == p["id"]


def test_assigned_assistant_provider_wins(env, client):
    add_provider("evaluate")
    reg = reg_mod.get_registry()
    q = reg.add("openai", "api_key", "Ikinci", SECRET + "x")
    reg.set_routing({"assistant": q["id"]})
    client.post("/api/assistant/messages", json={"text": "Merhaba"})
    assert env.built[-1]["id"] == q["id"]


def test_not_configured_409(env, client):
    r = client.post("/api/assistant/messages", json={"text": "Merhaba"})
    assert r.status_code == 409 and env.calls == []


def test_limited_409_no_call(env, client):
    p = add_provider("evaluate")
    reg_mod.get_registry().set_limited(p["id"], datetime.now(timezone.utc) + timedelta(hours=2))
    r = client.post("/api/assistant/messages", json={"text": "Merhaba"})
    assert r.status_code == 409 and r.json()["detail"]
    assert env.calls == [] and client.get("/api/assistant/threads").json() == []


def test_text_limit_400(env, client):
    add_provider()
    assert client.post("/api/assistant/messages", json={"text": "a" * 4001}).status_code == 400
    assert client.post("/api/assistant/messages", json={"text": "   "}).status_code == 400
    assert client.post("/api/assistant/messages", json={"text": "a" * 4000}).status_code == 200
    assert len(env.calls) == 1


def test_threads_list_get_delete(env, client):
    add_provider()
    long = "Gelen cevaplara bak " * 10
    tid = client.post("/api/assistant/messages", json={"text": long}).json()["thread_id"]
    lst = client.get("/api/assistant/threads").json()
    assert lst[0]["id"] == tid and len(lst[0]["title"]) <= 60 and "updated_at" in lst[0] and "job_id" in lst[0]
    t = client.get(f"/api/assistant/threads/{tid}").json()
    assert [m["role"] for m in t["messages"]] == ["user", "assistant"]
    assert client.delete(f"/api/assistant/threads/{tid}").status_code == 200
    assert client.get(f"/api/assistant/threads/{tid}").status_code == 404
    assert client.get("/api/assistant/threads").json() == []
    assert client.post("/api/assistant/messages", json={"thread_id": tid, "text": "x"}).status_code == 404


def test_two_users_isolated(env, client, tmp_path, monkeypatch):
    add_provider()
    tid = client.post("/api/assistant/messages", json={"text": "Birinci kullanıcı"}).json()["thread_id"]
    _use_user(tmp_path, "u2", monkeypatch)
    reg_mod.set_registry(reg_mod.ProviderRegistry(secrets=env.secrets))
    assert client.get("/api/assistant/threads").json() == []
    assert client.get(f"/api/assistant/threads/{tid}").status_code == 404
    assert client.delete(f"/api/assistant/threads/{tid}").status_code == 404
    _use_user(tmp_path, "u1", monkeypatch)
    assert len(client.get("/api/assistant/threads").json()) == 1
