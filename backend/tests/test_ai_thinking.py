"""Düşünme seviyesi: katalog, göç, GET/PUT, preset, sağlayıcıya iletim, yetki."""

from __future__ import annotations

import asyncio
import json
import sqlite3
import sys
import types as pytypes
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.ai.providers import cli as cli_mod
from app.ai.providers import registry as reg_mod
from app.ai.providers import thinking as th
from app.ai.providers.api import AnthropicAPIProvider, GeminiAPIProvider, OpenAIAPIProvider
from app.ai.providers.base import TASKS
from app.ai.providers.cli import ClaudeCLIProvider, CodexCLIProvider, GeminiCLIProvider
from app.ai.providers.presets import catalog
from tests.test_core_ai import FakeSecrets, client, env  # noqa: F401  (fixtures)

LEVELS = ["off", "low", "medium", "high"]
COMBOS = [("anthropic", "api_key"), ("anthropic", "cli"), ("openai", "api_key"),
          ("openai", "cli"), ("gemini", "api_key"), ("gemini", "cli")]


# --- katalog ---------------------------------------------------------------------------

def test_catalog_schema():
    data = catalog()
    assert data["checked_at"] == "2026-12-08" and data["thinking_levels"] == LEVELS
    got = [(p["type"], p["mode"]) for p in data["providers"]]
    assert sorted(got) == sorted(COMBOS)
    for p in data["providers"]:
        assert p["label"] and p["note"]
        assert p["sources"] and all(u.startswith("https://") for u in p["sources"])
        assert set(p["tasks"]) == set(TASKS) and len(p["tasks"]) == 9
        for t, r in p["tasks"].items():
            assert r["model"] and r["thinking"] in LEVELS
            assert r["reason"].strip() and "(" not in r["reason"] and "—" not in r["reason"]
        th_by = {t: r["thinking"] for t, r in p["tasks"].items()}
        assert th_by == {"cv": "high", "cover_letter": "high", "evaluate": "medium",
                         "validate": "medium", "enrich": "medium", "answers": "low",
                         "outreach": "low", "alerts": "off", "assistant": "medium"}


def test_catalog_models_kept():
    by = {(p["type"], p["mode"]): {t: r["model"] for t, r in p["tasks"].items()}
          for p in catalog()["providers"]}
    assert (by[("anthropic", "cli")]["cv"], by[("anthropic", "cli")]["evaluate"],
            by[("anthropic", "cli")]["alerts"]) == ("opus", "sonnet", "claude-haiku-5-5")
    assert by[("anthropic", "api_key")]["cv"] == "claude-opus-5-5"
    assert by[("openai", "api_key")]["alerts"] == "gpt-6-luna"
    for mode in ("api_key", "cli"):
        g = by[("gemini", mode)]
        hyd, lite = "gemini-4-hydrogen", "gemini-3.5-flash-lite"
        assert {t: g[t] for t in ("cv", "cover_letter", "enrich")} == dict.fromkeys(
            ("cv", "cover_letter", "enrich"), hyd)
        assert {t: g[t] for t in ("evaluate", "validate", "answers", "outreach", "alerts")} == \
            dict.fromkeys(("evaluate", "validate", "answers", "outreach", "alerts"), lite)
        assert "gemini-4-carbon" not in g.values()
    gem = next(p for p in catalog()["providers"] if (p["type"], p["mode"]) == ("gemini", "api_key"))
    assert "gemini-4-carbon" in gem["note"] and "AI Studio" in gem["note"]
    assert not any(ch.isdigit() for ch in gem["note"].replace("gemini-4", "").replace("3.5", "")
                   .replace("4 modellerinde", ""))  # kesin sayı yok
    assert any("rate-limits" in u for u in gem["sources"])
    for p in catalog()["providers"]:  # gerçek işi anlatan gerekçeler
        t = p["tasks"]
        assert "Hayat Belgesine göre" in t["validate"]["reason"] and "ilana bakmaz" in t["validate"]["reason"]
        assert "bağlantıları" in t["enrich"]["reason"]
        assert "Arama Profili" in t["evaluate"]["reason"]
        assert "alarmı e-postalarından" in t["alerts"]["reason"]
        assert "cover letter" in t["cover_letter"]["reason"]


def test_recommendations_endpoint_and_auth(client):
    r = client.get("/api/ai/recommendations")
    assert r.status_code == 200 and r.json() == catalog()
    from app.main import app
    assert TestClient(app).get("/api/ai/recommendations").status_code == 200  # yerelde giriş yok
    assert TestClient(app).get("/api/ai/recommendations", headers={"Origin": "https://evil.example"}).status_code == 403


# --- göç, GET/PUT, preset ------------------------------------------------------------------

def test_migration_adds_thinking_column_idempotently(tmp_path):
    db = str(tmp_path / "old.db")
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE ai_routing (task TEXT PRIMARY KEY, provider_id TEXT NOT NULL, model TEXT)")
    c.execute("INSERT INTO ai_routing VALUES ('cv', 'abc', 'm')")
    c.commit()
    c.close()
    reg_mod.init(db)
    reg_mod.init(db)
    c = sqlite3.connect(db)
    assert "thinking" in {r[1] for r in c.execute("PRAGMA table_info(ai_routing)")}
    assert c.execute("SELECT provider_id, model, thinking FROM ai_routing").fetchall() == [("abc", "m", None)]


def test_get_put_thinking(client):
    pid = client.post("/api/ai/providers", json={"type": "openai", "mode": "api_key",
                                                 "secret": "k"}).json()["id"]
    d = client.get("/api/ai/routing").json()
    assert d["thinking"] == {t: None for t in TASKS}
    r = client.put("/api/ai/routing", json={"cv": pid, "thinking": {"cv": "high"}})
    assert r.status_code == 200 and r.json()["thinking"]["cv"] == "high"
    # sağlayıcı aynı ve thinking verilmedi: korunur
    assert client.put("/api/ai/routing", json={"cv": pid}).json()["thinking"]["cv"] == "high"
    # GET yanıtı olduğu gibi PUT'a verilebilir
    assert client.put("/api/ai/routing", json=client.get("/api/ai/routing").json()).status_code == 200
    # yalnız thinking güncelle, null ile temizle
    assert client.put("/api/ai/routing", json={"thinking": {"cv": "off"}}).json()["thinking"]["cv"] == "off"
    assert client.put("/api/ai/routing", json={"thinking": {"cv": None}}).json()["thinking"]["cv"] is None
    # hatalar
    assert client.put("/api/ai/routing", json={"thinking": {"cv": "max"}}).status_code == 400
    assert client.put("/api/ai/routing", json={"thinking": {"cv": 3}}).status_code == 400
    assert client.put("/api/ai/routing", json={"thinking": {"nope": "low"}}).status_code == 400
    assert client.put("/api/ai/routing", json={"thinking": {"alerts": "low"}}).status_code == 400
    assert client.put("/api/ai/routing", json={"thinking": "low"}).status_code == 400


def test_thinking_reset_when_provider_changes(env):
    reg = reg_mod.get_registry()
    a = reg.add("anthropic", "api_key", "A", "k1")
    b = reg.add("openai", "api_key", "B", "k2")
    reg.set_routing({"cv": a["id"]}, {"cv": "m1"}, {"cv": "high"})
    reg.set_routing({"cv": a["id"]})
    assert reg.routing_thinking()["cv"] == "high" and reg.routing_models()["cv"] == "m1"
    reg.set_routing({"cv": b["id"]})
    assert reg.routing_thinking()["cv"] is None and reg.routing_models()["cv"] is None
    reg.set_routing({"cv": a["id"]}, None, {"cv": "low"})
    assert reg.routing_thinking()["cv"] == "low"
    reg.set_routing({"cv": None})
    assert reg.routing_thinking()["cv"] is None


@pytest.mark.parametrize("ptype,mode", COMBOS)
def test_preset_applies_thinking(client, ptype, mode):
    body = {"type": ptype, "mode": mode, "label": "P"}
    if (ptype, mode) not in (("openai", "cli"), ("gemini", "cli")):
        body["secret"] = "k"
    pid = client.post("/api/ai/providers", json=body).json()["id"]
    data = client.post("/api/ai/routing/preset", json={"provider_id": pid}).json()
    entry = next(p for p in catalog()["providers"] if (p["type"], p["mode"]) == (ptype, mode))
    for t in TASKS:
        assert data["thinking"][t] == entry["tasks"][t]["thinking"]
    assert data["thinking"]["cv"] == "high" and data["thinking"]["alerts"] == "off"
    assert client.get("/api/ai/routing").json() == data


def test_task_thinking_reaches_factory(env):
    seen = []
    from app.ai.providers.fake import FakeProvider

    def factory(rec, secret):
        seen.append(rec.get("thinking"))
        return FakeProvider(lambda s, p, sc: "OK", secret=secret)

    reg_mod.set_provider_factory(factory)
    reg = reg_mod.get_registry()
    p = reg.add("anthropic", "api_key", "A", "sk-x")
    reg.set_routing({"cv": p["id"], "alerts": p["id"]}, None, {"cv": "high"})
    reg.for_task("cv")
    reg.for_task("alerts")
    assert seen[-2:] == ["high", None]


# --- seviye -> parametre eşlemesi -------------------------------------------------------

def test_mapping_functions():
    assert [th.anthropic_effort("claude-opus-5-5", x) for x in LEVELS] == ["low", "low", "medium", "high"]
    assert th.anthropic_effort("claude-3-5-sonnet-latest", "high") is None
    assert th.anthropic_effort("claude-sonnet-5-5", None) is None
    assert [th.claude_cli_effort("opus", x) for x in LEVELS] == ["low", "low", "medium", "high"]
    assert th.claude_cli_effort("gpt-6", "low") is None
    assert [th.openai_effort("gpt-6.2-sol", x) for x in LEVELS] == ["low", "low", "medium", "high"]
    assert th.openai_effort("gpt-4o", "high") is None
    assert [th.gemini_level("gemini-4-hydrogen", x) for x in LEVELS] == ["LOW", "LOW", "MEDIUM", "HIGH"]
    assert [th.gemini_level("gemini-3.5-flash-lite", x) for x in LEVELS] == [
        "MINIMAL", "LOW", "MEDIUM", "HIGH"]
    assert th.gemini_level("gemini-2.5-flash", "high") is None
    assert th.gemini_level("gemini-4-hydrogen", "bogus") is None


class _Recorder:
    def __init__(self, reply):
        self.reply, self.kwargs = reply, None

    async def create(self, **kw):
        self.kwargs = kw
        return self.reply


def _fake_anthropic(monkeypatch, rec):
    mod = pytypes.ModuleType("anthropic")
    block = pytypes.SimpleNamespace(type="text", text="OK")
    mod.AsyncAnthropic = lambda **kw: pytypes.SimpleNamespace(
        messages=pytypes.SimpleNamespace(create=rec.create))
    monkeypatch.setitem(sys.modules, "anthropic", mod)
    rec.reply = pytypes.SimpleNamespace(content=[block])


@pytest.mark.parametrize("level,expected", [("off", "low"), ("low", "low"), ("medium", "medium"),
                                            ("high", "high"), (None, None)])
def test_anthropic_api_effort(monkeypatch, level, expected):
    rec = _Recorder(None)
    _fake_anthropic(monkeypatch, rec)
    p = AnthropicAPIProvider(secret="k", model="claude-opus-5-5", thinking=level)
    asyncio.run(p.generate("s", "u"))
    if expected is None:
        assert "output_config" not in rec.kwargs
    else:
        assert rec.kwargs["output_config"] == {"effort": expected}
    assert "thinking" not in rec.kwargs  # effort thinking nesnesine konmaz, tür ayrıca verilmez
    assert p.thinking_supported


def test_anthropic_api_unsupported_model_skipped(monkeypatch):
    rec = _Recorder(None)
    _fake_anthropic(monkeypatch, rec)
    p = AnthropicAPIProvider(secret="k", model="claude-3-5-haiku-latest", thinking="high")
    asyncio.run(p.generate("s", "u"))
    assert "output_config" not in rec.kwargs and not p.thinking_supported


def test_anthropic_api_effort_with_schema(monkeypatch):
    rec = _Recorder(None)
    mod = pytypes.ModuleType("anthropic")
    mod.AsyncAnthropic = lambda **kw: pytypes.SimpleNamespace(
        messages=pytypes.SimpleNamespace(create=rec.create))
    monkeypatch.setitem(sys.modules, "anthropic", mod)
    rec.reply = pytypes.SimpleNamespace(content=[pytypes.SimpleNamespace(type="tool_use",
                                                                         input={"a": 1})])
    p = AnthropicAPIProvider(secret="k", model="claude-sonnet-5-5", thinking="medium")
    out = asyncio.run(p.generate("s", "u", {"type": "object"}))
    assert out == {"a": 1}
    assert rec.kwargs["output_config"] == {"effort": "medium"}
    assert rec.kwargs["tool_choice"]["type"] == "tool"


@pytest.mark.parametrize("model,level,expected", [
    ("gpt-6.2-astra", "off", "low"), ("gpt-6.2-sol", "high", "high"),
    ("gpt-6-luna", "medium", "medium"), ("gpt-6.2-sol", None, None), ("my-custom", "high", None)])
def test_openai_api_reasoning_effort(monkeypatch, model, level, expected):
    rec = _Recorder(None)
    msg = pytypes.SimpleNamespace(content="OK")
    rec.reply = pytypes.SimpleNamespace(choices=[pytypes.SimpleNamespace(message=msg)])
    mod = pytypes.ModuleType("openai")
    mod.AsyncOpenAI = lambda **kw: pytypes.SimpleNamespace(
        chat=pytypes.SimpleNamespace(completions=pytypes.SimpleNamespace(create=rec.create)))
    monkeypatch.setitem(sys.modules, "openai", mod)
    asyncio.run(OpenAIAPIProvider(secret="k", model=model, thinking=level).generate("s", "u"))
    assert rec.kwargs.get("reasoning_effort") == expected


@pytest.mark.parametrize("model,level,expected", [
    ("gemini-4-hydrogen", "high", "HIGH"), ("gemini-4-hydrogen", "off", "LOW"),
    ("gemini-3.5-flash-lite", "off", "MINIMAL"), ("gemini-3.5-flash-lite", "medium", "MEDIUM"),
    ("gemini-4-hydrogen", None, None), ("gemini-2.5-flash", "high", None)])
def test_gemini_api_thinking_level(monkeypatch, model, level, expected):
    rec = _Recorder(None)
    rec.reply = pytypes.SimpleNamespace(text="OK")

    class Models:
        async def generate_content(self, **kw):
            rec.kwargs = kw
            return rec.reply

    from google import genai
    monkeypatch.setattr(genai, "Client", lambda **kw: pytypes.SimpleNamespace(
        aio=pytypes.SimpleNamespace(models=Models())))
    asyncio.run(GeminiAPIProvider(secret="k", model=model, thinking=level).generate("s", "u"))
    tc = rec.kwargs["config"].thinking_config
    if expected is None:
        assert tc is None
    else:
        assert tc.thinking_level.name == expected


def _capture_cli(monkeypatch, stdout):
    seen = {}

    async def fake_run(args, stdin, env, cwd, timeout):
        seen["args"], seen["env"], seen["cwd"] = args, env, cwd
        for i, a in enumerate(args):
            if a == "--output-last-message":
                Path(args[i + 1]).write_text("OK")
        gset = env.get("GEMINI_CLI_SYSTEM_SETTINGS_PATH")
        if gset:
            seen["settings"] = json.loads(Path(gset).read_text())
        return stdout

    monkeypatch.setattr(cli_mod, "run_cli", fake_run)
    return seen


@pytest.mark.parametrize("model,level,expected", [
    ("opus", "high", "high"), ("sonnet", "medium", "medium"),
    ("claude-haiku-5-5", "off", "low"), ("opus", None, None)])
def test_claude_cli_effort_flag(monkeypatch, model, level, expected):
    seen = _capture_cli(monkeypatch, json.dumps({"result": "OK"}))
    asyncio.run(ClaudeCLIProvider(secret="t", model=model, thinking=level).generate("s", "u"))
    a = seen["args"]
    if expected is None:
        assert "--effort" not in a
    else:
        assert a[a.index("--effort") + 1] == expected
    assert ClaudeCLIProvider(secret="t", model=model).thinking_supported


def test_claude_cli_unknown_model_skipped(monkeypatch):
    seen = _capture_cli(monkeypatch, json.dumps({"result": "OK"}))
    p = ClaudeCLIProvider(secret="t", model="llama", thinking="high")
    asyncio.run(p.generate("s", "u"))
    assert "--effort" not in seen["args"] and not p.thinking_supported


@pytest.mark.parametrize("model,level,expected", [
    ("gpt-6.2-astra", "high", 'model_reasoning_effort="high"'),
    ("gpt-6-luna", "off", 'model_reasoning_effort="low"'),
    ("gpt-6.2-sol", None, None), ("custom", "high", None)])
def test_codex_cli_reasoning_effort(monkeypatch, model, level, expected):
    seen = _capture_cli(monkeypatch, "")
    asyncio.run(CodexCLIProvider(model=model, thinking=level).generate("s", "u"))
    a = seen["args"]
    if expected is None:
        assert "-c" not in a
    else:
        assert a[a.index("-c") + 1] == expected
    assert a[-1] == "-"


@pytest.mark.parametrize("model,level,expected", [
    ("gemini-4-hydrogen", "high", "HIGH"), ("gemini-3.5-flash-lite", "off", "MINIMAL"),
    ("gemini-4-hydrogen", None, None), ("gemini-2.5-pro", "high", None), (None, "high", None)])
def test_gemini_cli_settings_override(monkeypatch, model, level, expected):
    seen = _capture_cli(monkeypatch, json.dumps({"response": "OK"}))
    asyncio.run(GeminiCLIProvider(model=model, thinking=level).generate("s", "u"))
    if expected is None:
        assert "GEMINI_CLI_SYSTEM_SETTINGS_PATH" not in seen["env"]
    else:
        ov = seen["settings"]["modelConfigs"]["overrides"][0]
        assert ov["match"] == {"model": model}
        assert ov["modelConfig"]["generateContentConfig"]["thinkingConfig"] == {
            "thinkingLevel": expected}
