"""Yalın değerlendirme ve artımlı arama: sabit sistem metni (Hayat Belgesinin tamamı), 5'li toplu
değerlendirme, eksik sonucun tekli yeniden denenmesi, ilan metni kırpma, yayın penceresi ve
known_ids. Gerçek yapay zekaya ya da siteye gidilmez (FakeProvider). Kişi sahte: Deniz Yılmaz."""

from __future__ import annotations

import asyncio
import re
from datetime import datetime, timedelta, timezone

import pytest

from app.ai.providers.base import ProviderLimited
from app.jobs import search_plan as sp
from app.jobs.models import JobPosting, JobStore
from tests.test_core_ai import assign_all, env  # noqa: F401
from tests.test_search_plan import PLAN, _li, _qs, _restore_portability  # noqa: F401
from tests.test_tenancy import _h, _two_users, app_client, multiuser  # noqa: F401


def run(coro):
    return asyncio.run(coro)


# Sahte Hayat Belgesi: ~12,8 bin karakter, 18 parça civarı.
LIFE = "\n\n".join(
    f"## Bölüm {i}\n- Deniz Yılmaz, Örnek Proje {i}: Python, Django, PostgreSQL ve Docker ile "
    f"stok takip servisi geliştirdi. " + "Ayrıntı cümlesi örnek metin. " * 22
    for i in range(18))
PROFILE = "Deniz Yılmaz. Yeni mezun backend geliştirici. Örnekşehir ya da uzaktan."


def _desc(n: int, long: bool = False) -> str:
    intro = ("Örnek Şirket hızla büyüyen, ödüllü, çok uluslu bir teknoloji firmasıdır. " * 40)
    reqs = (f"Aranan nitelikler:\n- {n % 3 + 2}+ years of Python experience\n- Docker knowledge\n"
            "- Bilgisayar mühendisliği mezunu\n- PostgreSQL deneyimi")
    perks = "Yan haklar: yemek kartı, özel sağlık sigortası, esnek saat. " * (60 if long else 20)
    return f"{intro}\n\n{perks}\n\n{reqs}"


def _job(n, long=False, score=80):
    return JobPosting(id=f"j{n}", source="test", external_id=str(n), url=f"https://e.x/{n}",
                      title=f"Backend Developer {n}", company="Örnek AŞ", location="Örnekşehir",
                      description=_desc(n, long), ats_score=score)


def _ok(job_id=None):
    d = {"profile_conflict": "none", "notes": [],
         "breakdown": [{"points": 15, "kind": "skill", "text": "Python"}]}
    return {**d, "job_id": job_id} if job_id else d


def _ids(prompt: str) -> list[str]:
    return re.findall(r"=== İLAN job_id: (\S+) ===", prompt)


@pytest.fixture
def le(env, monkeypatch):  # noqa: F811
    from app.ai import search_profile
    from app.knowledge import store as kstore
    from app.platform import db as platform_db

    kstore.add_document("deniz.md", LIFE.encode())
    search_profile.set_profile(PROFILE)
    store = JobStore(platform_db.default_db_path())
    run(store.init())
    env.store = store
    assign_all(env)
    return env


def _batch_responder(drop=(), broken=()):
    def respond(system, prompt, schema):
        if "results" in (schema or {}).get("properties", {}):
            out = []
            for jid in _ids(prompt):
                if jid in drop:
                    continue
                out.append(_ok("yanlis-" + jid) if jid in broken else _ok(jid))  # bozuk: yanlış kimlik
            return {"results": out}
        return _ok()
    return respond


# --- sabit sistem metni ---------------------------------------------------------------------

def test_system_identical_for_different_jobs_and_has_whole_life_doc(le):
    from app.ai import evaluate

    le.responder = lambda s, p, sc: _ok()
    run(evaluate.evaluate_job(_job(1), le.store))
    run(evaluate.evaluate_job(_job(2, long=True), le.store))
    s1, s2 = le.calls[0]["system"], le.calls[1]["system"]
    assert s1 == s2
    assert "Örnek Proje 0:" in s1 and "Örnek Proje 17:" in s1 and PROFILE in s1
    assert "Backend Developer 1" not in s1 and "Backend Developer 1" in le.calls[0]["prompt"]


def test_full_text_cap_is_job_independent(env):  # noqa: F811
    from app.knowledge import store as kstore

    kstore.add_document("a.md", ("A" * 20000).encode())
    kstore.add_document("b.md", ("B" * 20000).encode())
    kstore.add_document("c.md", b"C kisa")
    t = kstore.full_text(30000)
    assert len(t) <= 30000 and t.startswith("[a.md]") and "B" in t and "C kisa" not in t
    assert kstore.full_text(30000) == t


def test_other_tasks_still_use_chunk_search(le, monkeypatch):
    from app.ai import router

    seen = []
    monkeypatch.setattr(router, "_knowledge_context", lambda q, limit=10: seen.append(q) or "PARÇA")
    s = router.build_system("cover_letter", "Mektup yaz.", "Python")
    assert seen and "PARÇA" in s and "Örnek Proje 17:" not in s


# --- toplu değerlendirme --------------------------------------------------------------------

def test_batches_of_five_and_counts(le):
    from app.ai import evaluate

    run(le.store.upsert([_job(i) for i in range(12)]))
    le.responder = _batch_responder()
    stats = run(evaluate.evaluate_pending(le.store))
    assert stats["evaluated"] == 12 and stats["calls"] == 3  # 5 + 5 + 2
    sizes = [len(_ids(c["prompt"])) for c in le.calls]
    assert sorted(sizes) == [2, 5, 5]
    assert len({c["system"] for c in le.calls}) == 1
    jobs, _ = run(le.store.list(limit=100))
    assert all(j.ai_eval["score"] == 65 and j.ai_eval["decision"] == "apply" for j in jobs)


def test_single_job_uses_single_schema(le):
    from app.ai import evaluate

    run(le.store.upsert([_job(1)]))
    le.responder = _batch_responder()
    stats = run(evaluate.evaluate_pending(le.store))
    assert stats["calls"] == 1 and "results" not in le.calls[0]["schema"]["properties"]


def test_missing_or_broken_result_retried_alone(le):
    from app.ai import evaluate

    run(le.store.upsert([_job(i) for i in range(5)]))
    le.responder = _batch_responder(drop={"j1"}, broken={"j3"})
    stats = run(evaluate.evaluate_pending(le.store))
    assert stats["evaluated"] == 5 and stats["calls"] == 3
    singles = [c["prompt"] for c in le.calls[1:]]
    assert {re.search(r"Başlık: (.+)", p).group(1) for p in singles} == \
        {"Backend Developer 1", "Backend Developer 3"}
    assert run(le.store.get("j3")).ai_eval["score"] == 65


def test_provider_limited_leaves_rest_pending(le):
    from app.ai import evaluate

    run(le.store.upsert([_job(i) for i in range(8)]))
    n = {"c": 0}
    until = datetime.now(timezone.utc) + timedelta(hours=1)

    def respond(s, p, sc):
        n["c"] += 1
        if n["c"] > 1:
            raise ProviderLimited(until, "anthropic")
        return _batch_responder()(s, p, sc)
    le.responder = respond
    with pytest.raises(ProviderLimited):
        run(evaluate.evaluate_pending(le.store))
    jobs, _ = run(le.store.list(limit=100))
    assert sum(1 for j in jobs if (j.ai_eval or {}).get("decision")) == 5
    assert sum(1 for j in jobs if not (j.ai_eval or {}).get("decision")) == 3


def test_outdated_uses_batches(le):
    from app.ai import evaluate

    run(le.store.upsert([_job(i).model_copy(update={"ai_eval": {"score": 70, "decision": "maybe"}})
                         for i in range(6)]))
    le.responder = _batch_responder()
    stats = run(evaluate.evaluate_outdated(le.store))
    assert stats["evaluated"] == 6 and stats["calls"] == 2 and stats["remaining_outdated"] == 0


# --- ilan metni ----------------------------------------------------------------------------

def test_long_description_keeps_requirements():
    from app.ai.evaluate import DESC_MAX, eval_description

    d = _desc(1, long=True)
    assert len(d) > DESC_MAX
    out = eval_description(d)
    assert len(out) <= DESC_MAX
    for req in ("3+ years of Python experience", "Docker knowledge", "PostgreSQL deneyimi",
                "Aranan nitelikler"):
        assert req in out
    assert out.index("Python experience") < 200
    assert eval_description("kısa ilan") == "kısa ilan"


# --- ölçüm: eski yol / yeni yol ---------------------------------------------------------------

def test_measure_chars_per_job_old_vs_new(le, capsys):
    from app.ai import evaluate, router

    jobs = [_job(i, long=i % 2 == 0) for i in range(10)]
    # Eski yol: işe göre 16 Hayat Belgesi parçası + ilan metni 12000'e kadar, ilan başına bir çağrı.
    old = 0
    for j in jobs:
        prompt = evaluate.job_prompt(j).replace(evaluate.eval_description(j.description),
                                                (j.description or "")[:12000])
        system = router.build_system("evaluate", evaluate.EVAL_SYSTEM, prompt,
                                     knowledge_query=evaluate.knowledge_query(j),
                                     knowledge_limit=evaluate.EVAL_KNOWLEDGE_CHUNKS)
        old += len(system) + len(prompt)
    run(le.store.upsert(jobs))
    le.responder = _batch_responder()
    stats = run(evaluate.evaluate_pending(le.store))
    new = sum(len(c["system"]) + len(c["prompt"]) for c in le.calls)
    fresh = sum(len(c["prompt"]) for c in le.calls) + len(le.calls[0]["system"])
    old_avg, new_avg, fresh_avg = old / 10, new / 10, fresh / 10
    with capsys.disabled():
        print(f"\n[ölçüm] 10 ilan: eski {old_avg:.0f} kr/ilan, 10 çağrı; yeni {new_avg:.0f} kr/ilan, "
              f"{stats['calls']} çağrı (-%{100 * (1 - new_avg / old_avg):.0f}); önbellekli sistemle "
              f"yeni gönderilen {fresh_avg:.0f} kr/ilan (-%{100 * (1 - fresh_avg / old_avg):.0f})")
    assert stats["calls"] == 2 and new_avg < old_avg


# --- yayın penceresi -------------------------------------------------------------------------

def _done_run(hours_ago: float):
    from app.platform.db import connect
    from app.search import runs

    runs.init()
    fin = (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).isoformat()
    with connect() as c:
        c.execute("INSERT INTO search_runs (trigger, status, phase, started_at, finished_at) "
                  "VALUES ('manual','done','done',?,?)", (fin, fin))


def _windows(recent):
    out = {x["site"]: x for x in sp.phone_urls(sp.normalize(PLAN, "user"), recent=recent)}
    return ({_qs(u)["f_TPR"] for u in out["linkedin"]["urls"]},
            {_qs(u).get("fromage") for u in out["indeed"]["urls"]})


def test_window_no_run_recent_old(env):  # noqa: F811
    from app.search import runs

    assert runs.last_done_recent() is False
    _done_run(30)
    assert runs.last_done_recent() is False
    _done_run(2)
    assert runs.last_done_recent() is True
    assert _windows(True) == ({"r86400"}, {"1"})
    assert _windows(False) == ({"r604800"}, {"7"})
    assert sp.indeed_fromage(2) == 3 and sp.indeed_fromage(20) is None and sp.indeed_fromage(None) is None


def test_error_run_does_not_narrow_window(env):  # noqa: F811
    from app.platform.db import connect
    from app.search import runs

    runs.init()
    now = datetime.now(timezone.utc).isoformat()
    with connect() as c:
        c.execute("INSERT INTO search_runs (trigger, status, started_at, finished_at) "
                  "VALUES ('manual','error',?,?)", (now, now))
    assert runs.last_done_recent() is False


def test_phone_sources_window_and_known_ids(app_client):
    from app.platform import tenancy as _t
    from tests.test_live_check import _waiting_run

    c = app_client
    a, b = _two_users(c)
    ha, hb = _h(a["token"]), _h(b["token"])
    c.put("/api/search-plan", json=PLAN, headers=ha)
    c.put("/api/search-plan", json=PLAN, headers=hb)
    r = c.post("/api/jobs/ingest", json={"site": "linkedin", "jobs": [_li(1), _li(2)]}, headers=ha)
    assert r.status_code == 200, r.text
    with _t.use_user(a["user"]["id"]):
        _done_run(1)
    _waiting_run(a["user"]["id"])
    _waiting_run(b["user"]["id"])
    sa = {x["site"]: x for x in c.get("/api/jobs/phone-sources", headers=ha).json()}
    sb = {x["site"]: x for x in c.get("/api/jobs/phone-sources", headers=hb).json()}
    assert set(sa["linkedin"]["known_ids"]) == {"4000000001", "4000000002"}
    assert sa["indeed"]["known_ids"] == [] and sb["linkedin"]["known_ids"] == []  # yalıtım
    assert {_qs(u)["f_TPR"] for u in sa["linkedin"]["urls"]} == {"r86400"}
    assert {_qs(u)["f_TPR"] for u in sb["linkedin"]["urls"]} == {"r604800"}  # B'nin çalışması yok


def test_known_ids_30_days_limit_newest_first(tmp_path):
    store = JobStore(str(tmp_path / "j.db"))
    run(store.init())
    now = datetime.now(timezone.utc)
    jobs = [JobPosting(source="linkedin_phone", external_id=str(i), url=f"https://e.x/{i}", title="T",
                       collected_at=(now - timedelta(minutes=i)).isoformat()) for i in range(600)]
    jobs.append(JobPosting(source="linkedin_phone", external_id="eski", url="https://e.x/e", title="T",
                           collected_at=(now - timedelta(days=31)).isoformat()))
    jobs.append(JobPosting(source="indeed_phone", external_id="baska", url="https://e.x/b", title="T"))
    run(store.upsert(jobs))
    since = (now - timedelta(days=30)).isoformat()
    ids = run(store.known_external_ids(["linkedin", "linkedin_phone"], since, 500))
    assert len(ids) == 500 and ids[:3] == ["0", "1", "2"] and "eski" not in ids and "baska" not in ids


# --- durdurma (POST /api/ai/stop) -----------------------------------------------------------

def test_stop_evaluation_no_further_provider_calls(le, monkeypatch):
    from app.ai import evaluate
    from app.search import runs

    run(le.store.upsert([_job(i) for i in range(12)]))
    calls = []

    async def slow(*a, **k):
        calls.append(k.get("n_items"))
        await asyncio.sleep(30)

    monkeypatch.setattr(evaluate, "run_task", slow)

    async def go():
        t = asyncio.create_task(evaluate.evaluate_pending(le.store))
        await asyncio.sleep(0.05)
        assert evaluate.evaluating()
        res = runs.stop_user()
        stats = await t
        await asyncio.sleep(0.05)
        return res, stats
    res, stats = run(go())
    assert res == {"stopped": True, "what": ["evaluate"]}
    assert stats["stopped"] and stats["evaluated"] == 0 and calls == [5, 5]  # 2 eşzamanlı grup, yeniden çağrılmadı
    assert not evaluate.evaluating() and runs.stop_user() == {"stopped": False, "what": []}


def test_cancel_kills_cli_subprocess(monkeypatch, tmp_path):
    import sys

    from app.ai.providers import cli

    procs = []
    real = asyncio.create_subprocess_exec

    async def spy(*a, **k):
        p = await real(*a, **k)
        procs.append(p)
        return p
    monkeypatch.setattr(asyncio, "create_subprocess_exec", spy)

    async def go():
        t = asyncio.create_task(cli.run_cli([sys.executable, "-c", "import time; time.sleep(30)"],
                                            "", {"PATH": "/usr/bin:/bin:" + str(tmp_path)},
                                            str(tmp_path), 60))
        await asyncio.sleep(0.5)
        t.cancel()
        with pytest.raises(asyncio.CancelledError):
            await t
        return await asyncio.wait_for(procs[0].wait(), 5)
    assert run(go()) != 0  # sahte süreç sonlandırıldı


def test_stop_search_run_cancelled_and_isolated(app_client, monkeypatch):
    import time

    from app.ai.providers import registry as reg_mod
    from app.search import runs

    monkeypatch.setattr(reg_mod, "_registry", reg_mod._registry)  # süreç geneli kayıt sızmasın

    async def no_collect():
        return 0
    monkeypatch.setattr(runs, "collect_public", no_collect)
    monkeypatch.setattr(runs, "PHONE_TIMEOUT", 30.0)
    monkeypatch.setattr(runs, "PHONE_POLL", 0.02)
    c = app_client
    a, b = _two_users(c)
    ha, hb = _h(a["token"]), _h(b["token"])
    for h in (ha, hb):
        assert c.post("/api/search/runs", headers=h, json={}).status_code == 200
    for h in (ha, hb):
        for _ in range(250):
            if c.get("/api/search/runs/latest", headers=h).json()["status"] == "waiting_phone":
                break
            time.sleep(0.02)
    r = c.post("/api/ai/stop", headers=ha).json()
    assert r == {"stopped": True, "what": ["search"]}
    for _ in range(250):
        la = c.get("/api/search/runs/latest", headers=ha).json()
        if la["status"] == "cancelled":
            break
        time.sleep(0.02)
    assert la["status"] == "cancelled" and la["evaluating"] is False and "evaluated_calls" in la["counts"]
    assert c.get("/api/search/runs/latest", headers=hb).json()["status"] == "waiting_phone"  # B sürüyor
    assert c.post("/api/ai/stop", headers=ha).json() == {"stopped": False, "what": []}
    assert c.post("/api/ai/stop", headers=hb).json()["what"] == ["search"]
    for _ in range(250):  # B'nin görevi de kapansın (sonraki testlere sızmasın)
        if c.get("/api/search/runs/latest", headers=hb).json()["status"] == "cancelled":
            break
        time.sleep(0.02)
    assert c.get("/api/search/runs/latest", headers=hb).json()["status"] == "cancelled"
