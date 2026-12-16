"""İsteğe bağlı arama çalışmaları, bildirim ipuçları, zamanlanmış arama ve kaldırılan
zamanlanmış işler. Gerçek siteye ya da yapay zekaya gidilmez (FakeProvider, sahte toplayıcı)."""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.ai.providers.base import ProviderLimited
from app.alerts.parser import AlertLink
from app.jobs.models import JobPosting
from tests.test_core_ai import assign_all, env  # noqa: F401  (fixture)


def run(coro):
    return asyncio.run(coro)


def _job(n, score=80, ev=None):
    return JobPosting(source="test", external_id=str(n), url=f"https://e.x/{n}", title=f"Backend {n}",
                      company=f"Firma {n}", description="Python backend", ats_score=score, ai_eval=ev or {})


@pytest.fixture
def rs(env, monkeypatch):  # noqa: F811
    from app.api import deps
    from app.jobs.models import JobStore
    from app.platform import db as platform_db
    from app.platform import push
    from app.search import runs

    store = JobStore(platform_db.default_db_path())
    run(store.init())
    monkeypatch.setattr(runs, "_store", lambda: store)
    monkeypatch.setattr(push, "send_push", lambda *a, **k: 0)
    monkeypatch.setattr(runs, "POLL", 0.02)
    monkeypatch.setattr(runs, "_live", {})
    monkeypatch.setattr(runs, "_schedule_keys", {})
    # Puanlama: CV yok; test ilanları eşik üstü puan alır (ön süzgeç yine uygulanır).
    from app.jobs.prefilter import apply_prefilter
    monkeypatch.setattr(runs, "_score", lambda jobs: apply_prefilter(
        [j.model_copy(update={"ats_score": 80}) for j in jobs]))

    e = env
    e.order = []
    e.store = store
    e.runs = runs
    e.gmail_links = []
    e.internet_jobs = []

    monkeypatch.setattr(runs, "gmail_enabled", lambda: True)

    def read_links():
        e.order.append("gmail")
        return list(e.gmail_links)
    monkeypatch.setattr(runs, "read_gmail_links", read_links)

    async def collect_public():
        e.order.append("internet_collect")
        return await runs._upsert_new(e.internet_jobs)
    monkeypatch.setattr(runs, "collect_public", collect_public)

    e.hints = {"jobs": [], "queries": []}

    def responder(system, prompt, schema):
        if "queries" in (schema or {}).get("properties", {}):
            e.order.append("alerts")
            return e.hints
        title = next(l for l in prompt.splitlines() if l.startswith("Başlık: "))[8:]
        e.order.append(f"eval:{title}")
        return {"score": 90, "profile_conflict": "none" if "öner" in title or "1" in title else "exclude",
                "reasons": ["r"], "risks": [],
                "breakdown": [{"points": 20, "kind": "skill", "text": "Python"}]}
    e.responder = responder
    return e


# --- aşamalar ------------------------------------------------------------------------------

def test_two_phases_saved_first_then_internet(rs):
    runs = rs.runs
    assign_all(rs)
    run(rs.store.upsert([_job(1), _job(2), _job(3, ev={"decision": "skip", "score": 1})]))
    rs.gmail_links = [AlertLink("linkedin", "4100000009", "https://www.linkedin.com/jobs/view/4100000009",
                                title="Gmail Go Developer", company="Örnek")]
    rs.internet_jobs = [_job(21), _job(22)]

    async def go():
        r = runs.create()
        return await runs.execute(r["id"])
    res = run(go())
    assert res["status"] == "done" and res["phase"] == "done" and res["error"] is None
    o = rs.order
    # saved: Gmail -> kayıtlı ilanlar değerlendirilir; internet: toplama -> yeni ilanlar
    assert o[0] == "gmail" and o.index("internet_collect") > max(o.index("eval:Backend 1"),
                                                                  o.index("eval:Gmail Go Developer"))
    assert {"eval:Backend 21", "eval:Backend 22"} == set(o[o.index("internet_collect") + 1:])
    c = res["counts"]
    assert c["saved_found"] == 3 and c["saved_evaluated"] == 3  # 1, 2 ve Gmail ilanı (3 zaten değerlendirilmiş)
    assert c["internet_found"] == 2 and c["internet_evaluated"] == 2
    assert c["recommended"] == 2  # Backend 1 ve Backend 21
    assert "phone" not in res  # telefon aşaması yok (2026-12-16)
    from app.platform.db import connect
    with connect() as cx:
        texts = [r[0] for r in cx.execute("SELECT text FROM activity_log ORDER BY id")]
    assert "Test kayıtlı 3 ilana baktı, 1'sini önerdi" in texts
    assert "İnternette 2 yeni ilan buldu" in texts


def test_gmail_capture_without_ai(rs):
    runs = rs.runs
    rs.gmail_links = [AlertLink("indeed", "abc", "https://tr.indeed.com/viewjob?jk=abc", title="Python Dev"),
                      AlertLink("indeed", "cta", "https://tr.indeed.com/viewjob?jk=cta", title="İlanı görüntüle")]
    out = run(runs.capture_gmail())
    assert out == {"read": 2, "new": 1}
    assert rs.calls == []  # sağlayıcı hiç çağrılmadı (atanmamış olsa bile denenmedi)
    jobs, _ = run(rs.store.list())
    assert [j.title for j in jobs] == ["Python Dev"] and jobs[0].ai_eval == {} and jobs[0].status.value == "new"
    # periyodik iş de aynı: AI yok
    run(runs.gmail_capture_job())
    assert rs.calls == []


def test_notification_hints_become_jobs_and_queries(rs):
    from app.alerts import notifications as nt
    runs = rs.runs
    assign_all(rs)
    nt.add_items([
        {"package": "com.linkedin.android", "app": "LinkedIn", "title": "Yeni ilan",
         "text": "Örnek AŞ Backend Developer https://www.linkedin.com/jobs/view/4100000077", "posted_at": None},
        {"package": "com.indeed.android.jobsearch", "app": "Indeed", "title": "Size uygun",
         "text": "Mavi Bulut Go geliştirici arıyor", "posted_at": None}])
    ids = [i["id"] for i in nt.unprocessed()]
    rs.hints = {"jobs": [
        {"notification_id": ids[0], "title": "Backend Developer öner", "company": "Örnek AŞ",
         "url": "https://www.linkedin.com/jobs/view/4100000077"},
        {"notification_id": ids[1], "title": "Uydurma", "url": "https://uydurma.example.com/1"}],
        "queries": ["Mavi Bulut Go geliştirici", "mavi bulut go geliştirici", "  "]}
    r = runs.create()

    async def go():
        return await runs.execute(r["id"])
    res = run(go())
    assert res["status"] == "done"
    assert res["extra_queries"] == ["Mavi Bulut Go geliştirici"]
    jobs, _ = run(rs.store.list())
    assert [j.url for j in jobs] == ["https://www.linkedin.com/jobs/view/4100000077"]  # uydurma adres atıldı
    assert jobs[0].source == "linkedin_bildirim"
    assert rs.order.index("alerts") < rs.order.index("eval:Backend Developer öner")
    assert nt.count_unprocessed() == 0


def test_provider_limited_sets_error_with_reset_time(rs):
    runs = rs.runs
    assign_all(rs)
    run(rs.store.upsert([_job(1), _job(2)]))
    until = datetime.now(timezone.utc) + timedelta(hours=2)

    def limited(s, p, sc):
        raise ProviderLimited(until, "anthropic")
    rs.responder = limited
    r = runs.create()
    res = run(runs.execute(r["id"]))
    hhmm = until.astimezone(runs.TZ).strftime("%H:%M")
    assert res["status"] == "error" and res["phase"] == "saved"
    assert res["error"].startswith("Arama durdu: ") and hhmm in res["error"] and "kullanım sınırı" in res["error"]
    assert "internet_collect" not in rs.order
    # değerlendirilmeyen ilanlar sonraki çalışmaya kalır
    assert run(runs.count_unevaluated()) == 2 and runs.active() is None


def test_eval_limit_leaves_rest_for_next_run(rs, monkeypatch):
    runs = rs.runs
    assign_all(rs)
    monkeypatch.setattr(runs, "SAVED_EVAL_LIMIT", 2)
    monkeypatch.setattr(runs, "INTERNET_EVAL_LIMIT", 0 or 1)
    run(rs.store.upsert([_job(i) for i in range(1, 6)]))
    res = run(runs.execute(runs.create()["id"]))
    assert res["counts"]["saved_found"] == 5 and res["counts"]["saved_evaluated"] == 2
    assert run(runs.count_unevaluated()) == 3  # internet aşaması yalnız bu çalışmada yeni gelenlere bakar


def test_orphan_run_closed_after_restart(rs):
    runs = rs.runs
    r = runs.create()  # canlı görevi yok: süreç yeniden başlamış gibi
    assert runs.active() is None
    got = runs.latest()
    assert got["id"] == r["id"] and got["status"] == "error" and "yeniden başladı" in got["error"]


# --- uçlar ---------------------------------------------------------------------------------

@pytest.fixture
def api(rs):
    from app.alerts import routes as alerts_routes
    from app.platform.api import router as platform_router
    from app.search import routes as search_routes

    app = FastAPI()
    app.include_router(search_routes.router, prefix="/api/search")
    app.include_router(alerts_routes.router, prefix="/api/alerts")
    app.include_router(platform_router, prefix="/api")
    with TestClient(app) as c:
        c.rs = rs
        yield c


def _wait(c, pred, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        r = c.get("/api/search/runs/latest").json()
        if r and pred(r):
            return r
        time.sleep(0.02)
    raise AssertionError(c.get("/api/search/runs/latest").json())


def test_runs_endpoints_409_and_no_phone_stage(api, monkeypatch):
    c = api
    assign_all(c.rs)
    runs = c.rs.runs
    gate = [False]

    async def held_collect():  # toplama `gate` açılana kadar sürer: çalışma etkin kalır
        while not gate[0]:
            await asyncio.sleep(0.01)
        return 0
    monkeypatch.setattr(runs, "collect_public", held_collect)
    assert c.get("/api/search/runs/latest").json() is None
    r = c.post("/api/search/runs", json={})
    assert r.status_code == 200 and set(r.json()) >= {"id", "phase", "status", "counts", "started_at",
                                                      "finished_at", "error"}
    rid = r.json()["id"]
    dup = c.post("/api/search/runs", json={})
    assert dup.status_code == 409 and dup.json()["run"]["id"] == rid
    cur = _wait(c, lambda x: x["phase"] == "internet")
    assert cur["status"] == "running" and "phone" not in cur
    assert c.post(f"/api/search/runs/{rid}/phone-done", json={"found": 4}).status_code in (404, 405)
    assert c.get("/api/jobs/phone-sources").status_code in (404, 405)
    gate[0] = True
    done = _wait(c, lambda x: x["status"] == "done")
    assert done["counts"]["internet_found"] == 0
    act = c.get("/api/activity/today").json()
    assert act["last_run"]["id"] == rid and act["last_run"]["status"] == "done"
    assert act["saved_waiting"] == 0
    assert c.post("/api/search/runs", json={}).status_code == 200  # bittikten sonra yenisi başlar
    _wait(c, lambda x: x["status"] == "done")


def test_activity_saved_waiting_counts_jobs_and_notifications(api):
    c = api
    run(c.rs.store.upsert([_job(1), _job(2), _job(3, ev={"decision": "apply"}), _job(4, score=5)]))
    from app.alerts import notifications as nt
    nt.add_items([{"package": "com.linkedin.android", "app": "LinkedIn", "title": "a", "text": "b",
                   "posted_at": None}])  # eski (2026-12-16 öncesi) yakalanmış bildirim
    act = c.get("/api/activity/today").json()
    assert act["saved_waiting"] == 3 and act["last_run"] is None


def test_notifications_limits_dedupe_and_retention(api):
    from app.alerts import notifications as nt
    from app.platform.db import connect
    c = api
    item = {"package": "com.linkedin.android", "app": "LinkedIn", "title": "Yeni ilan", "text": "Backend",
            "posted_at": "2026-12-09T09:00:00Z"}
    # Android bildirim yakalama ucu kalktı (2026-12-16); liste ucu kalır.
    assert c.post("/api/alerts/notifications", json={"items": [item]}).status_code == 405
    assert nt.add_items([item, item, {**item, "text": "Başka"}])["created"] == 2
    assert nt.add_items([item])["created"] == 0
    got = c.get("/api/alerts/notifications?limit=1").json()["items"]
    assert len(got) == 1 and set(got[0]) == {"id", "package", "app", "title", "text", "posted_at",
                                             "received_at", "processed_at"}
    assert c.get("/api/alerts/notifications?limit=0").status_code == 422
    assert c.get("/api/alerts/notifications?limit=101").status_code == 422
    old = (datetime.now(timezone.utc) - timedelta(days=31)).isoformat()
    with connect() as cx:
        cx.execute("UPDATE alert_notifications SET received_at=? WHERE text='Başka'", (old,))
    assert [i["text"] for i in c.get("/api/alerts/notifications").json()["items"]] == ["Backend"]
    assert nt.count_unprocessed() == 1


# --- ayarlar ve zamanlama --------------------------------------------------------------------

def test_search_schedule_setting_validation_and_auto_packet_ignored(api):
    c = api
    s = c.get("/api/settings").json()
    assert s["search_schedule"] == {"enabled": False, "times": ["09:00"]}
    assert "auto_packet_daily_limit" not in s
    for bad in ({"enabled": True, "times": ["9:00"]}, {"enabled": True, "times": ["24:00"]},
                {"enabled": True, "times": ["08:00", "09:00", "10:00", "11:00"]}, {"enabled": "evet", "times": []},
                {"enabled": True, "times": []}, {"enabled": False, "times": ["09:00"], "x": 1}, ["09:00"]):
        assert c.put("/api/settings", json={"search_schedule": bad}).status_code == 400, bad
    r = c.put("/api/settings", json={"search_schedule": {"enabled": True, "times": ["18:30", "08:00", "08:00"]},
                                     "auto_packet_daily_limit": 9})
    assert r.status_code == 200
    assert r.json()["search_schedule"] == {"enabled": True, "times": ["08:00", "18:30"]}
    assert "auto_packet_daily_limit" not in r.json()


def test_scheduled_tick_starts_run_only_when_enabled(rs):
    from app.platform.settings import set_setting
    runs = rs.runs
    at = datetime(2026, 12, 9, 6, 0, tzinfo=timezone.utc)  # Istanbul 09:00

    async def tick(now):
        r = await runs.scheduled_tick(now)
        if r:
            await asyncio.sleep(0)
            runs._live[runs._key(r["id"])].cancel()
        return r
    assert run(tick(at)) is None  # varsayılan kapalı
    set_setting("search_schedule", {"enabled": True, "times": ["09:00"]})
    assert run(tick(at + timedelta(minutes=1))) is None  # saat tutmuyor
    r = run(tick(at))
    assert r and r["trigger"] == "schedule"
    assert run(tick(at)) is None  # aynı dakikada ikinci kez başlamaz


def test_scheduled_jobs_do_not_call_ai(rs, monkeypatch):
    """Zamanlanmış işler listesinde sağlayıcı çağıran iş yok; kaldırılan işler kayıtlı değil."""
    from app.ai import router
    from app.api.routes import core_ai
    from app.outreach import routes as outreach_routes
    from app.platform import scheduler, setup

    monkeypatch.setattr(scheduler, "_jobs", {})
    monkeypatch.setattr(scheduler, "start", lambda: None)
    from app.platform import auth
    monkeypatch.setattr(auth, "init", lambda: None)
    monkeypatch.setattr(auth, "is_initialized", lambda: True)
    core_ai.init()
    outreach_routes.init()
    run(setup.startup())
    names = set(scheduler.jobs())
    assert not names & {"collect_jobs", "evaluate_new", "outreach_drafts", "auto_packet"}
    assert names == {"cv_retention", "auto_backup", "shared_backup", "outreach_send",
                     "outreach_inbox", "gmail_alerts_capture", "search_schedule"}
    calls = []

    async def no_ai(*a, **k):
        calls.append(a[0])
        raise AssertionError("zamanlanmış iş yapay zeka çağırdı")
    monkeypatch.setattr(router, "run_task", no_ai)
    from app.ai import evaluate
    monkeypatch.setattr(evaluate, "run_task", no_ai)
    assign_all(rs)
    run(rs.store.upsert([_job(1)]))
    # yapay zeka çağırabilecek tek adaylar: Gmail okuma ve (kapalı) zamanlanmış arama
    for name in ("gmail_alerts_capture", "search_schedule"):
        run(scheduler._jobs[name].func())
    assert calls == [] and rs.calls == [] and rs.runs.latest() is None


def test_capture_gmail_enriches_only_new_kariyernet(rs, monkeypatch):
    from app.alerts import enrich
    runs = rs.runs
    monkeypatch.setattr(runs, "ENRICH_GAP", 0)
    asked = []

    def fake(job):
        asked.append(job.url)
        return job.model_copy(update={"description": "Ayrıntı"})
    monkeypatch.setattr(enrich, "enrich_kariyernet", fake)
    k1 = AlertLink("kariyernet", "1", "https://www.kariyer.net/is-ilani/a-1", title="Python Dev")
    rs.gmail_links = [k1, AlertLink("linkedin", "2", "https://www.linkedin.com/jobs/view/2", title="Go Dev"),
                      AlertLink("indeed", "3", "https://tr.indeed.com/viewjob?jk=3", title="Java Dev")]
    out = run(runs.capture_gmail())
    assert out["new"] == 3 and asked == [k1.url] and rs.calls == []
    jobs, _ = run(rs.store.list())
    assert {j.source: j.description for j in jobs}["kariyernet"] == "Ayrıntı"
    asked.clear()
    run(runs.capture_gmail())  # zaten kayıtlı: istek yok
    assert asked == []


def test_capture_gmail_enrich_error_keeps_skeleton(rs, monkeypatch):
    from app.alerts import enrich
    runs = rs.runs
    monkeypatch.setattr(runs, "ENRICH_GAP", 0)

    def boom(job):
        raise RuntimeError("ağ")
    monkeypatch.setattr(enrich, "enrich_kariyernet", boom)
    rs.gmail_links = [AlertLink("kariyernet", "1", "https://www.kariyer.net/is-ilani/a-1", title="Python Dev")]
    assert run(runs.capture_gmail())["new"] == 1
    jobs, _ = run(rs.store.list())
    assert len(jobs) == 1 and jobs[0].description == "" and rs.calls == []


def test_collect_counts_new_user_seeded_jobs_count_as_new(rs):
    from app.jobs.models import JobPosting
    jobs = [JobPosting(source="remoteok", external_id=str(i), url=f"https://x.example/{i}", title="Dev")
            for i in range(3)]
    assert run(rs.store.upsert(jobs, seeded=True)) == 3
    from app.jobs.service import _known_ids
    assert run(_known_ids(rs.store)) == set()  # tohumlanan satırlar "yeni" sayılır
    assert run(rs.store.upsert(jobs)) == 3  # kullanıcının ilk toplaması: yeni
    assert run(rs.store.upsert(jobs)) == 0  # ikincisinde artık bilinen
