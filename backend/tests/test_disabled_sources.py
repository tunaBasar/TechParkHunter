"""Kapalı kaynak ilanları: listede, eval-stats'ta, değerlendirme kuyruğunda gizlenir; açılınca döner."""
import asyncio

from tests.test_tenancy import _h, _two_users, app_client, multiuser  # noqa: F401

from app.api.deps import get_job_store
from app.jobs.models import JobPosting
from app.platform import tenancy


def _job(source, n, status="new", ev=None):
    return JobPosting(source=source, external_id=str(n), url=f"https://e.x/{source}/{n}", title=f"Backend {n}",
                      company="Firma", description="Python backend", ats_score=80, status=status,
                      ai_eval=ev or {})


def _seed(uid):
    jobs = [_job("remoteok", 1), _job("wwr_fullstack", 2), _job("wwr_fullstack", 3, status="applied"),
            _job("wwr_fullstack", 4, status="shortlisted"), _job("manual", 5), _job("shared", 6),
            _job("linkedin_phone", 7), _job("wwr_fullstack", 8, ev={"score": 60, "decision": "maybe"})]
    with tenancy.use_user(uid):
        store = get_job_store()
        asyncio.run(store.init())
        asyncio.run(store.upsert(jobs))
    return {j.external_id: j.id for j in jobs}


def _ids(c, h, **q):
    r = c.get("/api/jobs/", headers=h, params={"limit": 100, **q}).json()
    return {j["id"] for j in r["jobs"]}, r["total"]


def test_disabled_source_hidden_and_restored(app_client, multiuser):  # noqa: F811
    c = app_client
    a, _b = _two_users(c)
    h = _h(a["token"])
    ids = _seed(a["user"]["id"])
    assert _ids(c, h)[1] == 8
    assert c.put("/api/jobs/sources/wwr_fullstack", headers=h, json={"enabled": False}).status_code == 200
    got, total = _ids(c, h)
    # kapalı kaynaktan yalnız başvurulmuş ve kaydedilmiş (shortlisted) kalır
    assert got == {ids[k] for k in "1 3 4 5 6 7".split()} and total == 6
    assert _ids(c, h, sort="fit")[0] == got
    assert ids["2"] not in _ids(c, h, q="Backend")[0]
    c.put("/api/jobs/sources/wwr_fullstack", headers=h, json={"enabled": True})
    assert _ids(c, h)[1] == 8


def test_eval_stats_consistent(app_client, multiuser):  # noqa: F811
    c = app_client
    a, _b = _two_users(c)
    h = _h(a["token"])
    _seed(a["user"]["id"])
    before = c.get("/api/jobs/eval-stats", headers=h).json()
    assert before["unevaluated"] == 6 and before["outdated_evals"] == 1 and before["evaluated"] == 0
    c.put("/api/jobs/sources/wwr_fullstack", headers=h, json={"enabled": False})
    after = c.get("/api/jobs/eval-stats", headers=h).json()
    # gizlenen: ilan 2 (değerlendirilmemiş) ve 8 (eski puanlı); applied zaten sayılmaz, shortlisted kalır
    assert after["unevaluated"] == 5 and after["outdated_evals"] == 0


def test_phone_source_hidden_only_when_user_closed(app_client, multiuser):  # noqa: F811
    c = app_client
    a, _b = _two_users(c)
    h = _h(a["token"])
    ids = _seed(a["user"]["id"])
    # LinkedIn varsayılan kapalı ama kullanıcı kapatmadı: telefon ilanı görünür
    assert ids["7"] in _ids(c, h)[0]
    c.put("/api/jobs/sources/linkedin", headers=h, json={"enabled": True})
    c.put("/api/jobs/sources/linkedin", headers=h, json={"enabled": False})
    assert ids["7"] not in _ids(c, h)[0]
    assert ids["5"] in _ids(c, h)[0] and ids["6"] in _ids(c, h)[0]


def test_eval_queue_and_assistant_skip_disabled(app_client, multiuser):  # noqa: F811
    from app.search import runs

    c = app_client
    a, _b = _two_users(c)
    h = _h(a["token"])
    ids = _seed(a["user"]["id"])
    c.put("/api/jobs/sources/wwr_fullstack", headers=h, json={"enabled": False})
    with tenancy.use_user(a["user"]["id"]):
        store = get_job_store()
        jobs, _ = asyncio.run(store.list(min_score=1, limit=1000))
        assert ids["2"] not in {j.id for j in jobs}
        hidden = asyncio.run(store.get(ids["2"]))
        assert store.is_hidden(hidden)  # asistan bu ilanı bağlama almaz
        assert not store.is_hidden(asyncio.run(store.get(ids["3"])))
        todo = [hidden, asyncio.run(store.get(ids["1"]))]
        seen = []

        async def fake_eval(batch, store_, st, on_progress=None):
            seen.extend(j.id for j in batch)
            return []
        import app.ai.evaluate as ev
        orig = ev.evaluate_jobs
        ev.evaluate_jobs = fake_eval
        try:
            asyncio.run(runs._eval_batch(todo, {"calls": 0, "errors": [], "evaluated": 0, "apply": []}, None))
        finally:
            ev.evaluate_jobs = orig
        assert seen == [ids["1"]]


def test_new_default_sources_are_added_disabled(tmp_path):
    """Sonradan eklenen varsayılan kaynaklar kullanıcının dosyasına KAPALI eklenir (kendiliğinden ağ yok)."""
    from app.jobs import sources

    sources.sources_path(str(tmp_path)).parent.mkdir(parents=True, exist_ok=True)
    sources.save_sources(str(tmp_path), {"sources": [{"id": "benim", "type": "rss", "name": "Benim", "enabled": True}],
                                         "title_keywords": [], "title_exclude": []})
    cfg = sources.load_sources(str(tmp_path))
    by_id = {s["id"]: s for s in cfg["sources"]}
    assert by_id["benim"]["enabled"] is True
    added = [s for s in cfg["sources"] if s["id"] != "benim"]
    assert added and all(s["enabled"] is False for s in added)
