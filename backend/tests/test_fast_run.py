"""Hızlı arama: paralel aşamalar, değerlendirme boru hattı, kaynak bütçesi, eşzamanlılık
sınırları, phone-progress, collect-stop ve Durdur. Gerçek siteye ya da yapay zekaya gidilmez."""

from __future__ import annotations

import asyncio
import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.jobs.models import JobPosting
from tests.test_core_ai import assign_all, env  # noqa: F401  (fixture)
from tests.test_search_runs import _job, rs  # noqa: F401  (fixture)


def run(coro):
    return asyncio.run(coro)


async def _until(pred, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("koşul gerçekleşmedi")


@pytest.fixture
def slow(rs, monkeypatch):  # noqa: F811
    """Sunucu toplaması `gate` açılana kadar sürer."""
    runs = rs.runs
    rs.gate = None
    rs.server_cancelled = False

    async def collect_public():
        rs.order.append("internet_collect")
        rs.gate = asyncio.Event()
        try:
            await rs.gate.wait()
        except asyncio.CancelledError:
            rs.server_cancelled = True
            raise
        return await runs._upsert_new(rs.internet_jobs)
    monkeypatch.setattr(runs, "collect_public", collect_public)
    monkeypatch.setattr(runs, "PHONE_TIMEOUT", 30.0)
    assign_all(rs)
    return rs


def test_phases_parallel_and_done_condition(slow):
    rs, runs = slow, slow.runs
    rs.internet_jobs = [_job(21)]

    async def go():
        r = runs.create()
        t = asyncio.create_task(runs.execute(r["id"]))
        await _until(lambda: rs.gate is not None and runs.get(r["id"])["status"] == "waiting_phone")
        cur = runs.get(r["id"])
        assert runs.waiting_phone_run()["id"] == r["id"]  # phone-sources run_id döner
        assert cur["progress"]["server"]["state"] == "running"
        assert cur["progress"]["phone"]["state"] == "running"
        # telefon ilanı sunucu toplaması sürerken değerlendirilir
        await rs.store.upsert([_job(31)])
        runs.phone_ingested()
        await _until(lambda: "eval:Backend 31" in rs.order)
        await asyncio.to_thread(runs.phone_done, r["id"], 1)
        await _until(lambda: runs.get(r["id"])["status"] == "running")
        await asyncio.sleep(0.1)
        assert runs.get(r["id"])["status"] == "running"  # sunucu bitmeden done olmaz
        rs.gate.set()
        return await t
    res = run(go())
    assert res["status"] == "done" and res["phone"]["status"] == "done"
    assert res["counts"]["internet_found"] == 2 and res["counts"]["internet_evaluated"] == 2
    assert res["progress"]["server"]["state"] == "done" and res["progress"]["ai"]["done"] >= 2
    assert rs.order.index("eval:Backend 31") < rs.order.index("eval:Backend 21")


def test_stop_cancels_everything(slow):
    rs, runs = slow, slow.runs

    async def go():
        r = runs.create()
        runs._live[runs._key(r["id"])] = asyncio.create_task(runs.execute(r["id"]))
        t = runs._live[runs._key(r["id"])]
        await _until(lambda: rs.gate is not None and runs.get(r["id"])["status"] == "waiting_phone")
        assert runs.stop_user()["what"] == ["search"]
        return await t
    res = run(go())
    assert res["status"] == "cancelled" and rs.server_cancelled


def test_collect_stop_evaluates_only_collected(slow):
    rs, runs = slow, slow.runs

    async def go():
        r = runs.create()
        runs._live[runs._key(r["id"])] = t = asyncio.create_task(runs.execute(r["id"]))
        await _until(lambda: rs.gate is not None and runs.get(r["id"])["status"] == "waiting_phone")
        # değerlendirme kilitli: ilan bekler, sayılır
        from app.ai import evaluate
        async with evaluate._lock:
            await rs.store.upsert([_job(41)])
            out = await runs.collect_stop(r["id"])
        assert out == {"ok": True, "to_evaluate": 1}
        await _until(lambda: rs.server_cancelled and runs.get(r["id"])["phone"]["status"] == "stopped")
        await rs.store.upsert([_job(42)])  # durdurmadan sonra gelen: kaydedilir, değerlendirilmez
        runs.phone_ingested()
        assert runs.phone_progress(r["id"], "linkedin", 1, 2) == {"ok": True, "late": True}
        return await t
    res = run(go())
    assert res["status"] == "done" and res["phone"]["status"] == "stopped"
    assert "Toplama durduruldu" in res["notes"]
    assert "eval:Backend 41" in rs.order and "eval:Backend 42" not in rs.order
    with pytest.raises(runs.RunStateError):
        run(runs.collect_stop(res["id"]))


def test_source_budget_keeps_partial(tmp_path, monkeypatch):
    from app.jobs import sources
    from app.jobs.collectors.common import partial_sink

    cancelled: list[str] = []

    async def slow_src(src, cfg):
        sink = partial_sink.get()
        j = JobPosting(source=src["id"], external_id="1", url="https://e.x/1", title="Backend Developer")
        sink[j.external_id] = j
        try:
            await asyncio.Event().wait()  # asla bitmez: yalnız bütçe iptali sonlandırır
        except asyncio.CancelledError:
            cancelled.append(src["id"])
            raise
        return [j]

    async def fast_src(src, cfg):
        await asyncio.sleep(0)
        return [JobPosting(source=src["id"], external_id="2", url="https://e.x/2", title="Python Developer")]
    monkeypatch.setitem(sources.COLLECTORS, "slowx", slow_src)
    monkeypatch.setitem(sources.COLLECTORS, "fastx", fast_src)
    monkeypatch.setattr(sources, "SOURCE_BUDGET", 0.3)
    cfg = {"sources": [{"id": "a", "type": "slowx", "name": "Yavaş", "enabled": True},
                       {"id": "b", "type": "fastx", "name": "Hızlı", "enabled": True},
                       {"id": "c", "type": "fastx", "name": "Hızlı2", "enabled": True}],
           "title_keywords": ["developer"], "title_exclude": []}
    sources.sources_path(str(tmp_path)).parent.mkdir(parents=True, exist_ok=True)
    sources.save_sources(str(tmp_path), cfg)
    seen = []
    jobs, rep = run(sources.collect_all(str(tmp_path), on_running=lambda n: seen.append(sorted(n))))
    assert cancelled == ["a"]  # bütçe yavaş kaynağı iptal etti (saat bağımsız kanıt)
    assert rep.per_source["a"] == {"status": "ok", "found": 1, "partial": True}
    assert rep.per_source["b"]["found"] == 1 and {j.source for j in jobs} == {"a", "b", "c"}
    assert ["Hızlı", "Hızlı2", "Yavaş"] in seen and seen[-1] == []


def test_resolve_many_concurrency_and_budget(monkeypatch):
    from app.jobs import apply_resolve as ar

    live = {"n": 0, "max": 0}

    async def fake(job, **k):
        live["n"] += 1
        live["max"] = max(live["max"], live["n"])
        await asyncio.sleep(0.05 if job.external_id != "slow" else 30)
        live["n"] -= 1
        return {"url": f"https://boards.greenhouse.io/x/{job.external_id}", "source": "page"}
    monkeypatch.setattr(ar, "resolve_detailed", fake)
    monkeypatch.setattr(ar, "eligible", lambda j: True)
    jobs = [JobPosting(source="wwr", external_id=str(i), url=f"https://weworkremotely.com/{i}", title="Dev")
            for i in range(10)]
    jobs.append(JobPosting(source="wwr", external_id="slow", url="https://weworkremotely.com/s", title="Dev"))
    t0 = time.monotonic()
    out = run(ar.resolve_many(jobs, budget=3.0))
    assert live["max"] == 4 and len(out) == 10 and time.monotonic() - t0 < 10


def test_polite_same_host_gap():
    from app.jobs import apply_resolve as ar

    stamps = []

    async def go():
        async def hit():
            await ar._polite("https://h.example/a", 0.1)
            stamps.append(time.monotonic())
        await asyncio.gather(hit(), hit(), hit())
    run(go())
    gaps = [b - a for a, b in zip(stamps, stamps[1:])]
    assert all(g >= 0.09 for g in gaps)


def test_eval_two_concurrent_calls(monkeypatch, rs):  # noqa: F811
    from app.ai import evaluate

    live = {"n": 0, "max": 0, "calls": 0}

    async def fake(task, system, prompt, schema, **k):
        live["n"] += 1
        live["calls"] += 1
        live["max"] = max(live["max"], live["n"])
        await asyncio.sleep(0.05)
        live["n"] -= 1
        ids = [ln.split("job_id: ")[1].split(" ")[0] for ln in prompt.splitlines() if "job_id: " in ln]
        return {"results": [{"job_id": i, "breakdown": [], "profile_conflict": "none"} for i in ids]}
    monkeypatch.setattr(evaluate, "run_task", fake)
    jobs = [_job(i) for i in range(20)]
    run(rs.store.upsert(jobs))
    st: dict = {}
    run(evaluate.evaluate_jobs(jobs, rs.store, st))
    assert live["max"] == 2 and live["calls"] == 4 and st["evaluated"] == 20


@pytest.fixture
def api(slow):
    from app.search import routes as search_routes

    app = FastAPI()
    app.include_router(search_routes.router, prefix="/api/search")
    with TestClient(app) as c:
        c.rs = slow
        yield c


def _wait(c, pred, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        r = c.get("/api/search/runs/latest").json()
        if r and pred(r):
            return r
        time.sleep(0.02)
    raise AssertionError(c.get("/api/search/runs/latest").json())


def test_phone_progress_endpoint(api):
    c = api
    runs = c.rs.runs
    rid = c.post("/api/search/runs", json={}).json()["id"]
    _wait(c, lambda x: x["status"] == "waiting_phone")
    url = f"/api/search/runs/{rid}/phone-progress"
    assert c.post(f"/api/search/runs/{rid + 5}/phone-progress",
                  json={"site": "linkedin", "done": 1, "total": 2}).status_code == 404
    for bad in ({"site": "kariyernet", "done": 1, "total": 2}, {"site": "linkedin", "done": -1, "total": 2},
                {"site": "indeed", "done": 1, "total": 1001}):
        assert c.post(url, json=bad).status_code == 422
    before = runs._clock() - 5
    runs._phone_seen[runs._key(rid)] = before
    assert c.post(url, json={"site": "linkedin", "done": 4, "total": 12}).json() == {"ok": True}
    assert runs._phone_seen[runs._key(rid)] > before  # zamanlayıcı tazelendi
    r = c.get("/api/search/runs/latest").json()
    assert r["progress"]["phone"]["sites"] == {"linkedin": {"done": 4, "total": 12}, "indeed": None}
    assert r["collected_new"] == 0
    assert c.post(f"/api/search/runs/{rid}/collect-stop").json()["ok"] is True
    done = _wait(c, lambda x: x["status"] == "done")
    assert done["phone"]["status"] == "stopped" and done["progress"]["server"]["state"] == "stopped"
    assert c.post(url, json={"site": "indeed", "done": 1, "total": 1}).json() == {"ok": True, "late": True}
    assert c.post(f"/api/search/runs/{rid}/collect-stop").status_code == 409
    assert c.post(f"/api/search/runs/{rid + 5}/collect-stop").status_code == 404
