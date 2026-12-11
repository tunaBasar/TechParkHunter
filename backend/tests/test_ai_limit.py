"""Kullanım sınırı: hata ayrıştırma, limited_until, zamanlanmış işler, elle iş 409."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone

import pytest

from app.ai.providers import registry as reg_mod
from app.ai.providers.base import (Provider, ProviderError, ProviderLimited, is_limit_text,
                                   parse_reset)
from app.ai.providers import cli as cli_mod
from tests.test_core_ai import assign_all, client, env  # noqa: F401  (fixture)

CLI_JSON = ('{"type":"result","is_error":true,"api_error_status":429,"api_error_type":'
            '"rate_limit_error","api_error":"usage_limit_reached","result":"You\'ve hit your '
            '5-hour limit · resets 10:30am (UTC)"}')


def test_parse_reset_variants():
    now = datetime(2026, 12, 9, 8, 54, tzinfo=timezone.utc)
    assert parse_reset("resets 10:30am (UTC)", now) == datetime(2026, 12, 9, 10, 30, tzinfo=timezone.utc)
    assert parse_reset("resets 3pm (UTC)", now).hour == 15
    assert parse_reset("resets 8:00am (UTC)", now) == datetime(2026, 12, 10, 8, 0, tzinfo=timezone.utc)
    assert parse_reset("resets 1pm (Europe/Istanbul)", now).hour == 10
    assert parse_reset("bilinmeyen", now) == now + timedelta(hours=1)


def test_claude_cli_json_is_limited(monkeypatch):
    async def fake_run(args, stdin, env, cwd, timeout):
        return CLI_JSON
    monkeypatch.setattr(cli_mod, "run_cli", fake_run)
    p = cli_mod.ClaudeCLIProvider(secret="tok-abcdef")
    with pytest.raises(ProviderLimited) as e:
        asyncio.run(p.generate("s", "p"))
    assert e.value.resets_at.hour == 10 and e.value.resets_at.minute == 30
    assert "Claude'un kullanım sınırı doldu" in str(e.value)


def test_cli_nonzero_exit_with_limit_json(monkeypatch):
    async def fake_proc(*a, **k):
        class P:
            returncode = 1

            async def communicate(self, _):
                return CLI_JSON.encode(), b""
        return P()
    monkeypatch.setattr(cli_mod.shutil, "which", lambda *a, **k: "/bin/claude")
    monkeypatch.setattr(cli_mod.asyncio, "create_subprocess_exec", fake_proc)
    with pytest.raises(ProviderLimited):
        asyncio.run(cli_mod.run_cli(["claude"], "", {}, "/tmp", 5))


def test_api_429_is_limited():
    class RateLimitError(Exception):
        status_code = 429

    class P(Provider):
        type, mode = "openai", "api_key"

        async def _generate_text(self, *a):
            raise RateLimitError("Error code: 429 - insufficient_quota")
    with pytest.raises(ProviderLimited) as e:
        asyncio.run(P(secret="sk-secret-1234").generate("s", "p"))
    assert e.value.provider_type == "openai"
    # 429 olmayan hata sıradan ProviderError kalır
    class Boom(Exception):
        status_code = 500

    class Q(P):
        async def _generate_text(self, *a):
            raise Boom("x")
    with pytest.raises(ProviderError) as e2:
        asyncio.run(Q().generate("s", "p"))
    assert not isinstance(e2.value, ProviderLimited)
    assert is_limit_text("RESOURCE_EXHAUSTED") and not is_limit_text("boom")


def _limit_responder(env):
    def r(system, prompt, schema):
        raise ProviderLimited(datetime.now(timezone.utc) + timedelta(hours=3), "anthropic")
    env.responder = r


def test_limit_recorded_and_scheduled_jobs_do_not_call(env, client, monkeypatch):
    from app.api import deps
    monkeypatch.setattr(deps, "get_job_store", lambda: client.store)
    from app.ai.router import run_task

    pid = assign_all(env)
    _limit_responder(env)
    with pytest.raises(ProviderLimited):
        asyncio.run(run_task("evaluate", "s", "p"))
    reg = reg_mod.get_registry()
    rec = reg.get(pid)
    assert rec["limited_until"] and rec["status"] != "error"
    n = len(env.calls)
    # sınırdayken sağlayıcı hiç çağrılmaz
    with pytest.raises(ProviderLimited):
        asyncio.run(run_task("outreach", "s", "p"))
    assert len(env.calls) == n


def test_manual_job_gets_409(env, client):
    pid = assign_all(env)
    _limit_responder(env)
    job = asyncio.run(_add_job(client.store))
    r = client.post(f"/api/jobs/{job}/evaluate")
    assert r.status_code == 409 and "Claude'un kullanım sınırı doldu" in r.json()["detail"]
    r = client.post(f"/api/jobs/{job}/evaluate")  # ikinci kez sağlayıcıya gitmeden
    assert r.status_code == 409 and "yeniden açılır" in r.json()["detail"]


def test_start_packet_raises_when_limited(env, client):
    from app.apply import packets
    pid = assign_all(env)
    reg_mod.get_registry().set_limited(pid, datetime.now(timezone.utc) + timedelta(hours=1))
    with pytest.raises(ProviderLimited):
        asyncio.run(packets.start_packet("whatever"))


async def _add_job(store):
    from app.jobs.models import JobPosting
    j = JobPosting(source="manual", external_id="L1", url="https://x.test/L1", title="Backend",
                   company="Acme", description="python")
    await store.upsert([j])
    return j.id


def test_parse_reset_weekly_formats():
    from app.ai.providers.base import local_when
    now = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)
    ist = lambda *a: datetime(*a, tzinfo=timezone(timedelta(hours=3))).astimezone(timezone.utc)  # noqa: E731
    assert parse_reset("You've hit your weekly limit · resets Dec 15, 9am (Europe/Istanbul)", now) == ist(2026, 12, 15, 9)
    assert parse_reset("resets December 15 at 9:30pm (UTC)", now) == datetime(2026, 12, 15, 21, 30, tzinfo=timezone.utc)
    assert parse_reset("resets 15 Dec 09:00 (UTC)", now) == datetime(2026, 12, 15, 9, tzinfo=timezone.utc)
    assert parse_reset("resets Mon 10:00 (UTC)", now) == datetime(2026, 12, 14, 10, tzinfo=timezone.utc)
    assert parse_reset("resets Wednesday 9am (UTC)", now) == datetime(2026, 12, 16, 9, tzinfo=timezone.utc)
    assert parse_reset("resets in 3 days", now) == now + timedelta(days=3)
    assert parse_reset("resets in 5 hours", now) == now + timedelta(hours=5)
    assert parse_reset("resets 2026-12-15T07:00:00Z", now) == datetime(2026, 12, 15, 7, tzinfo=timezone.utc)
    assert parse_reset("resets 2026-12-15T10:00:00+03:00", now) == datetime(2026, 12, 15, 7, tzinfo=timezone.utc)


def test_parse_reset_year_rollover_and_default():
    now = datetime(2026, 12, 30, 12, 0, tzinfo=timezone.utc)
    assert parse_reset("resets Jan 3, 9am (UTC)", now) == datetime(2027, 1, 3, 9, tzinfo=timezone.utc)
    assert parse_reset("resets Dec 1, 9am (UTC)", now) == datetime(2027, 12, 1, 9, tzinfo=timezone.utc)
    assert parse_reset("weekly limit reached", now) == now + timedelta(hours=6)
    assert parse_reset("weekly limit, resets soon", now) == now + timedelta(hours=6)
    assert parse_reset("rate limit", now) == now + timedelta(hours=1)


def test_local_when_turkish_message():
    from app.ai.providers.base import local_when
    now = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)
    assert local_when(datetime(2026, 12, 9, 15, 0, tzinfo=timezone.utc), now) == "18:00"
    assert local_when(datetime(2026, 12, 10, 6, 0, tzinfo=timezone.utc), now) == "yarın 09:00"
    assert local_when(datetime(2026, 12, 15, 6, 0, tzinfo=timezone.utc), now) == "15 Aralık 09:00"
    exc = ProviderLimited(datetime.now(timezone.utc) + timedelta(days=5), "anthropic")
    assert "Claude'un kullanım sınırı doldu, " in str(exc) and "'da yeniden açılır" in str(exc)
    assert any(mn in str(exc) for mn in ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz",
                                         "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"])
