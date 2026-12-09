"""Faz B: oturum tazeleme (çerez süresi, kontrol önbelleği, 429, geçiş push'u, günlük iş)."""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from tests.test_live_check import StatusCtx
from tests.test_live_login import FakeCtx, SECRET, _ck, _fake_session, client  # noqa: F401


@pytest.fixture(autouse=True)
def _linkedin_as_server_site(request):
    """Bu dosyadaki mekanizma testleri LinkedIn'i sunucu sitesi olarak kullanır (eski düzen)."""
    if request.node.name in []:
        yield
        return
    request.getfixturevalue("server_linkedin")
    yield


@pytest.fixture(autouse=True)
def _restore_state():
    from app.platform import portability, scheduler

    saved, jobs = dict(portability._sections), dict(scheduler._jobs)
    yield
    portability._sections.clear()
    portability._sections.update(saved)
    scheduler._jobs.clear()
    scheduler._jobs.update(jobs)
    from app.ai.providers.registry import set_registry

    set_registry(None)


@pytest.fixture
def pushes(monkeypatch):
    sent = []
    monkeypatch.setattr("app.platform.push.send_push", lambda title, body, url="/": sent.append((title, body, url)) or 1)
    return sent


def _set(key, value):
    from app.platform.settings import set_setting

    set_setting(key, value)


def _ago(hours):
    return (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()


def _post_check(client, site="linkedin"):
    return client.post(f"/api/live/sites/{site}/check", headers=client.h)


def test_cookies_without_expires_get_365_days(client, monkeypatch):
    import time

    import app.automation.browser as b

    ctx = FakeCtx()
    monkeypatch.setattr(b, "browser_session", _fake_session(ctx))
    r = client.post("/api/live/cookies", headers=client.h, json={"site": "linkedin", "cookies": [_ck()]})
    assert r.status_code == 200
    (c,) = ctx.added[0]
    assert abs(c["expires"] - (time.time() + 365 * 86400)) < 120
    from app.live.cookies import with_expiry

    keep = with_expiry([{"name": "a", "value": "b", "url": "https://x", "expires": 1900000000}], now=0)
    assert keep[0]["expires"] == 1900000000


def test_check_cache_linkedin_15min_others_2min(client, monkeypatch):
    import app.automation.browser as b
    from app.live import cookies as ck

    ctx = StatusCtx([200, 200, 200])
    monkeypatch.setattr(b, "browser_session", _fake_session(ctx))
    r1 = _post_check(client).json()
    assert r1["cached"] is False and r1["reason"] == "verified" and ctx.opened == 1
    r2 = _post_check(client).json()
    assert r2 == {"site": "linkedin", "logged_in": True, "reason": "verified", "cached": True} and ctx.opened == 1
    # LinkedIn için 10 dk önceki sonuç hâlâ geçerli, 20 dk önceki değil
    _set("live_last_check", {"linkedin": {"at": _ago(10 / 60), "logged_in": True, "reason": "verified"}})
    assert _post_check(client).json()["cached"] is True
    _set("live_last_check", {"linkedin": {"at": _ago(20 / 60), "logged_in": True, "reason": "verified"}})
    assert _post_check(client).json()["cached"] is False and ctx.opened == 2
    # diğer site: 1 dk geçerli, 3 dk geçersiz
    ctx2 = FakeCtx("https://www.youthall.com/tr/youth/applications/")
    monkeypatch.setattr(b, "browser_session", _fake_session(ctx2))
    _set("live_last_check", {"youthall": {"at": _ago(1 / 60), "logged_in": True, "reason": "verified"}})
    assert _post_check(client, "youthall").json()["cached"] is True
    _set("live_last_check", {"youthall": {"at": _ago(3 / 60), "logged_in": True, "reason": "verified"}})
    assert _post_check(client, "youthall").json()["cached"] is False
    # hata sonucu önbelleğe girmez
    _set("live_last_check", {"linkedin": {"at": _ago(0), "logged_in": None, "reason": "error"}})
    assert ck.cached_check("linkedin") is None


def test_429_rate_limited_no_retry_and_24h_pause(client, monkeypatch):
    import app.automation.browser as b
    from app.live import refresh

    ctx = StatusCtx([429, 200])
    monkeypatch.setattr(b, "browser_session", _fake_session(ctx))
    r = _post_check(client).json()
    assert r == {"site": "linkedin", "logged_in": None, "reason": "rate_limited", "cached": False}
    assert ctx.opened == 1  # yeniden deneme yok
    _set("live_cookies_at", {"linkedin": _ago(100)})
    assert refresh.due_sites() == []  # 24 saat yoklanmaz
    _set("live_last_check", {"linkedin": {"at": _ago(25), "logged_in": None, "reason": "rate_limited"}})
    assert refresh.due_sites() == ["linkedin"]


def test_status_needs_reconnect(client, pushes):
    _set("live_cookies_at", {"linkedin": _ago(5)})
    _set("live_last_check", {"linkedin": {"at": _ago(1), "logged_in": False, "reason": "not_logged_in"}})
    rows = {x["site"]: x for x in client.get("/api/live/sites/status", headers=client.h).json()}
    assert rows["linkedin"]["needs_reconnect"] is True
    assert rows["youthall"]["needs_reconnect"] is False and rows["indeed"]["needs_reconnect"] is False
    _set("live_last_check", {"linkedin": {"at": _ago(1), "logged_in": True, "reason": "verified"}})
    assert {x["site"]: x for x in client.get("/api/live/sites/status", headers=client.h).json()}["linkedin"]["needs_reconnect"] is False
    # hiç bağlanmamış site çıkışta "yeniden bağlan" demez
    _set("live_last_check", {"youthall": {"at": _ago(1), "logged_in": False, "reason": "not_logged_in"}})
    assert {x["site"]: x for x in client.get("/api/live/sites/status", headers=client.h).json()}["youthall"]["needs_reconnect"] is False


def test_transition_push_once(client, monkeypatch, pushes):
    import app.automation.browser as b
    from app.live import cookies as ck

    monkeypatch.setattr(ck, "CACHE_SECONDS", {})
    monkeypatch.setattr(ck, "DEFAULT_CACHE_SECONDS", 0)
    ok = FakeCtx()
    monkeypatch.setattr(b, "browser_session", _fake_session(ok))
    assert _post_check(client).json()["logged_in"] is True and pushes == []
    out = FakeCtx("https://www.linkedin.com/login")
    monkeypatch.setattr(b, "browser_session", _fake_session(out))
    assert _post_check(client).json()["reason"] == "not_logged_in"
    assert pushes == [("Platform bağlantısı koptu", "LinkedIn bağlantısı koptu. Platformlar'dan yeniden bağlan.", "/platformlar")]
    assert _post_check(client).json()["reason"] == "not_logged_in"
    assert len(pushes) == 1  # ikinci çıkışta tekrar yok
    assert SECRET not in str(pushes)


def test_daily_job_20h_rule_and_run(client, monkeypatch, pushes):
    import app.automation.browser as b
    from app.live import refresh
    from app.live import cookies as ck

    _set("live_cookies_at", {"linkedin": _ago(300), "youthall": _ago(300), "kariyernet": _ago(300), "indeed": _ago(300)})
    # yalnız check=server olan siteler (indeed phone, kariyernet none hariç)
    assert refresh.due_sites() == ["linkedin", "youthall"]
    _set("live_verified_at", {"linkedin": _ago(5), "youthall": _ago(21)})
    assert refresh.due_sites() == ["youthall"]  # linkedin 20 saatten yeni doğrulandı: atla
    ctx = FakeCtx("https://www.youthall.com/tr/youth/applications/")
    opened = []
    monkeypatch.setattr(b, "browser_session", _fake_session(ctx))
    done = asyncio.run(refresh.refresh_job())
    assert done == ["youthall"]
    assert ck.last_verified("youthall") > datetime.now(timezone.utc) - timedelta(minutes=1)
    assert asyncio.run(refresh.refresh_job()) == []  # artık hepsi taze
    # çerezi olmayan site yoklanmaz
    _set("live_cookies_at", {})
    _set("live_verified_at", {})
    assert refresh.due_sites() == []


def test_daily_job_transition_push_and_busy(client, monkeypatch, pushes):
    import app.automation.browser as b
    from app.live import refresh

    _set("live_cookies_at", {"linkedin": _ago(300)})
    _set("live_last_check", {"linkedin": {"at": _ago(30), "logged_in": True, "reason": "verified"}})
    _set("live_verified_at", {"linkedin": _ago(30)})
    monkeypatch.setattr(b, "browser_session", _fake_session(FakeCtx("https://www.linkedin.com/login")))
    assert asyncio.run(refresh.refresh_job()) == ["linkedin"]
    assert len(pushes) == 1 and pushes[0][2] == "/platformlar"
    # tarayıcı meşgulse sessizce ertelenir
    _set("live_verified_at", {"linkedin": _ago(30)})
    monkeypatch.setattr(b, "browser_session", _fake_session(FakeCtx(), busy=True))
    assert asyncio.run(refresh.refresh_job()) == []


def test_refresh_times_window_and_registration(client):
    from app.live.refresh import refresh_times
    from app.platform import scheduler, setup

    seen = set()
    for d in range(1, 29):
        (t,) = refresh_times(datetime(2026, 12, d, 12, 0))
        assert "09:00" <= t < "22:00"
        seen.add(t)
    assert len(seen) > 5  # günden güne değişir
    assert refresh_times(datetime(2026, 12, 3)) == refresh_times(datetime(2026, 12, 3, 20))  # gün içinde sabit
    asyncio.run(setup.startup())
    try:
        assert "session_refresh" in scheduler.jobs()
    finally:
        asyncio.run(setup.shutdown())


def test_transition_uses_last_known_state(client, monkeypatch, pushes):
    import app.automation.browser as b
    from app.live import cookies as ck

    monkeypatch.setattr(ck, "CACHE_SECONDS", {})
    monkeypatch.setattr(ck, "DEFAULT_CACHE_SECONDS", 0)

    def run(ctx):
        monkeypatch.setattr(b, "browser_session", _fake_session(ctx))
        return _post_check(client).json()

    assert run(FakeCtx())["reason"] == "verified"
    assert run(StatusCtx([429]))["reason"] == "rate_limited"
    assert run(StatusCtx([403]))["reason"] == "blocked"
    assert pushes == []
    assert run(FakeCtx("https://www.linkedin.com/login"))["reason"] == "not_logged_in"
    assert len(pushes) == 1  # verified -> rate_limited -> blocked -> not_logged_in: tek bildirim
    run(FakeCtx("https://www.linkedin.com/login"))
    run(StatusCtx([429]))
    run(FakeCtx("https://www.linkedin.com/login"))
    assert len(pushes) == 1  # not_logged_in tekrarlarında yok
    run(FakeCtx())  # yeniden bağlandı
    run(FakeCtx("https://www.linkedin.com/login"))
    assert len(pushes) == 2
