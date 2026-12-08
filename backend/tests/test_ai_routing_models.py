"""Görev bazlı model dağılımı: göç, geçersiz kılma, preset, geriye uyum."""

from __future__ import annotations

import asyncio
import sqlite3

import pytest

from app.ai.providers import registry as reg_mod
from app.ai.providers.fake import FakeProvider
from app.ai.providers.presets import catalog
from tests.test_core_ai import FakeSecrets, client, env  # noqa: F401  (fixtures)

TASKS = reg_mod.TASKS


def test_migration_adds_model_column_idempotently(tmp_path):
    db = str(tmp_path / "old.db")
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE ai_routing (task TEXT PRIMARY KEY, provider_id TEXT NOT NULL)")
    c.execute("INSERT INTO ai_routing VALUES ('cv', 'abc')")
    c.commit()
    c.close()
    reg_mod.init(db)
    reg_mod.init(db)
    c = sqlite3.connect(db)
    assert "model" in {r[1] for r in c.execute("PRAGMA table_info(ai_routing)")}
    assert c.execute("SELECT provider_id, model FROM ai_routing").fetchall() == [("abc", None)]


def test_task_model_override_reaches_provider(env):
    seen = []

    def factory(rec, secret):
        seen.append(rec["model"])
        return FakeProvider(lambda s, p, sc: "OK", secret=secret)

    reg_mod.set_provider_factory(factory)
    reg = reg_mod.get_registry()
    p = reg.add("anthropic", "api_key", "A", "sk-x", model="own-model")
    reg.set_routing({"cv": p["id"], "alerts": p["id"]}, {"cv": "claude-opus-5-5"})
    rec, _ = reg.for_task("cv")
    assert rec["model"] == "claude-opus-5-5" and seen[-1] == "claude-opus-5-5"
    reg.for_task("alerts")
    assert seen[-1] == "own-model"  # görevde model yoksa sağlayıcının kendi modeli
    assert reg.get(p["id"])["model"] == "own-model"


def test_model_kept_when_provider_same_reset_when_changed(env):
    reg = reg_mod.get_registry()
    a = reg.add("anthropic", "api_key", "A", "k1")
    b = reg.add("openai", "api_key", "B", "k2")
    reg.set_routing({"cv": a["id"]}, {"cv": "m1"})
    reg.set_routing({"cv": a["id"]})
    assert reg.routing_models()["cv"] == "m1"
    reg.set_routing({"cv": b["id"]})
    assert reg.routing_models()["cv"] is None
    reg.set_routing({"cv": a["id"]}, {"cv": "m1"})
    reg.set_routing({}, {"cv": None})
    assert reg.routing_models()["cv"] is None


@pytest.mark.parametrize("ptype,mode,secret", [
    ("anthropic", "api_key", "k"), ("anthropic", "cli", "k"), ("openai", "api_key", "k"),
    ("openai", "cli", None), ("gemini", "api_key", "k"), ("gemini", "cli", None)])
def test_preset_every_type_mode(client, ptype, mode, secret):
    body = {"type": ptype, "mode": mode, "label": "P"}
    if secret:
        body["secret"] = secret
    pid = client.post("/api/ai/providers", json=body).json()["id"]
    r = client.post("/api/ai/routing/preset", json={"provider_id": pid})
    assert r.status_code == 200
    data = r.json()
    entry = next(p for p in catalog()["providers"] if (p["type"], p["mode"]) == (ptype, mode))
    for t in TASKS:
        assert data[t] == pid
        assert data["models"][t] == entry["tasks"][t]["model"]
    if ptype == "gemini":  # ücretsiz katman: hydrogen yalnız cv, cover_letter, enrich
        assert data["models"]["cv"] == "gemini-4-hydrogen"
        assert data["models"]["evaluate"] == "gemini-3.5-flash-lite"
        assert "gemini-4-carbon" not in data["models"].values()
    else:
        assert len(set(data["models"].values())) == 3
    assert client.get("/api/ai/routing").json() == data


def test_preset_tasks_subset_and_errors(client):
    a = client.post("/api/ai/providers", json={"type": "openai", "mode": "api_key",
                                               "secret": "k"}).json()["id"]
    b = client.post("/api/ai/providers", json={"type": "anthropic", "mode": "cli",
                                               "secret": "k"}).json()["id"]
    client.post("/api/ai/routing/preset", json={"provider_id": a})
    r = client.post("/api/ai/routing/preset", json={"provider_id": b, "tasks": ["cv", "alerts"]})
    d = r.json()
    assert d["cv"] == b and d["models"]["cv"] == "opus"
    assert d["alerts"] == b and d["models"]["alerts"] == "claude-haiku-5-5"
    assert d["evaluate"] == a and d["models"]["evaluate"] == "gpt-6.2-sol"
    assert client.post("/api/ai/routing/preset",
                       json={"provider_id": "yok"}).status_code == 404
    assert client.post("/api/ai/routing/preset",
                       json={"provider_id": a, "tasks": ["x"]}).status_code == 400


def test_get_put_backward_compatible(client):
    pid = client.post("/api/ai/providers", json={"type": "openai", "mode": "api_key",
                                                 "secret": "k"}).json()["id"]
    d = client.get("/api/ai/routing").json()
    assert all(d[t] is None for t in TASKS) and d["models"] == {t: None for t in TASKS}
    # eski biçim: yalnızca görev -> id
    r = client.put("/api/ai/routing", json={"evaluate": pid})
    assert r.status_code == 200 and r.json()["evaluate"] == pid
    assert r.json()["models"]["evaluate"] is None
    # GET yanıtı olduğu gibi PUT'a geri verilebilir (web istemcisi böyle yapıyor)
    assert client.put("/api/ai/routing", json=client.get("/api/ai/routing").json()).status_code == 200
    # isteğe bağlı models
    r = client.put("/api/ai/routing", json={"cv": pid, "models": {"cv": "gpt-6.2-astra"}})
    assert r.json()["models"]["cv"] == "gpt-6.2-astra"
    assert client.put("/api/ai/routing", json={"models": {"nope": "m"}}).status_code == 400
    assert client.put("/api/ai/routing", json={"models": {"alerts": "m"}}).status_code == 400
    assert client.put("/api/ai/routing", json={"bilinmeyen": pid}).status_code == 400
    assert client.put("/api/ai/routing", json={"cv": "yok"}).status_code == 400
