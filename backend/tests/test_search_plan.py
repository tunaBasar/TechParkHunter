"""LinkedIn yalnız telefonda + arama planı + telefon adresleri + toplama etkinliği.

Gerçek siteye ya da gerçek yapay zekaya istek atılmaz; sağlayıcı FakeProvider, profil sahte kişi.
"""
import asyncio
import json
from contextlib import asynccontextmanager
from urllib.parse import parse_qs, urlsplit

import pytest

from app.ai.providers.fake import FakeProvider
from app.jobs import search_plan as sp
from tests.test_live_login import _ck  # noqa: F401
from tests.test_tenancy import _h, _two_users, app_client, multiuser  # noqa: F401

# Sahte kişi (gerçek bir kişiye ait değildir).
PROFILE = "Deniz Örnek. Yeni mezun backend geliştirici. Örnekşehir ya da uzaktan çalışmak istiyor."
PLAN = {"keywords": ["backend developer", "yazılım geliştirici", "Go"],
        "places": [{"name": "Örnekşehir", "mode": "office"}, {"name": "Türkiye", "mode": "remote"}],
        "levels": ["entry", "junior"], "posted_within_days": 7}


@pytest.fixture(autouse=True)
def _restore_portability():
    from app.platform import portability

    saved = dict(portability._sections)
    yield
    portability._sections.clear()
    portability._sections.update(saved)


def _qs(url):
    return {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}


def _fake_ai(monkeypatch, responder):
    """run_task gerçek yolunu (şema doğrulaması dahil) FakeProvider ile çalıştırır."""
    import app.ai.router as router

    prov = FakeProvider(responder)

    class Reg:
        def for_task(self, task):
            assert task == "evaluate"
            return {"label": "Sahte", "type": "fake", "mode": "fake"}, prov

        secrets = type("S", (), {"names": lambda self: [], "get": lambda self, n: None})()

    monkeypatch.setattr(router, "get_registry", lambda: Reg())
    return prov


# --- 1) LinkedIn yalnız telefonda --------------------------------------------------------------

def test_sites_linkedin_phone_only_flags():
    from app.live.sites import SITE_BY_NAME, linkedin_server_enabled, public_sites

    li = next(s for s in public_sites() if s["site"] == "linkedin")
    assert (li["server_reachable"], li["phone_collect"], li["check"]) == (False, True, "phone")
    assert SITE_BY_NAME["linkedin"]["domains"] == ["linkedin.com"]
    assert linkedin_server_enabled() is False


def test_cookies_linkedin_not_stored_old_client_ok(app_client, monkeypatch):
    import app.automation.browser as b

    def boom(*a, **k):
        raise AssertionError("tarayıcı açılmamalı")
    monkeypatch.setattr(b, "browser_session", boom)
    c = app_client
    a, _ = _two_users(c)
    h = _h(a["token"])
    r = c.post("/api/live/cookies", headers=h,
               json={"site": "linkedin", "user_agent": "UA", "cookies": [_ck(), {"name": "JSESSIONID", "value": "v",
                                                                               "url": "https://www.linkedin.com"}]})
    assert r.status_code == 200
    assert r.json() == {"ok": True, "site": "linkedin", "added": 0, "stored": False, "logged_in": None,
                        "reason": "phone_only", "rejected": 0}
    st = {x["site"]: x for x in c.get("/api/live/sites/status", headers=h).json()}["linkedin"]
    assert st["cookies_present"] is False and st["last_check"] is None and st["needs_reconnect"] is False
    assert c.post("/api/live/sites/linkedin/check", headers=h).status_code == 409


def test_refresh_and_push_skip_linkedin(monkeypatch, tmp_path):
    from app.live import cookies as ck
    from app.live import refresh
    from app.platform import db as platform_db
    from app.platform.settings import set_setting

    platform_db.set_db_path(str(tmp_path / "t.db"))
    try:
        set_setting(ck.COOKIES_KEY, {"linkedin": "2026-01-01T00:00:00+00:00", "youthall": "2026-01-01T00:00:00+00:00"})
        assert refresh.due_sites() == ["youthall"]
        pushes = []
        monkeypatch.setattr("app.platform.push.send_push", lambda *a: pushes.append(a))
        asyncio.run(ck._notify_if_dropped("linkedin", True, False))
        assert pushes == []
        # check_login linkedin: tarayıcıya gitmeden no_check
        assert asyncio.run(ck.check_login(object(), "linkedin")) == (None, "no_check")
    finally:
        platform_db.set_db_path(None)


def test_server_linkedin_collector_phone_only(tmp_path, monkeypatch):
    from app.jobs import sources

    async def boom(src, cfg):
        raise AssertionError("sunucu LinkedIn toplayıcısı çalışmamalı")
    monkeypatch.setitem(sources.COLLECTORS, "linkedin", boom)
    cfg = sources.load_sources(str(tmp_path))
    assert next(s for s in cfg["sources"] if s["id"] == "linkedin")["enabled"] is False
    sources.update_source(str(tmp_path), "linkedin", {"enabled": True})
    jobs, rep = asyncio.run(sources.collect_all(str(tmp_path)))
    assert rep.per_source["linkedin"]["status"] == "phone_only"
    assert not [j for j in jobs if j.source == "linkedin"]


class FakeBrowserCtx:
    def __init__(self):
        self.jar = [{"name": "li_at", "domain": ".linkedin.com"}, {"name": "JSESSIONID", "domain": "www.linkedin.com"},
                    {"name": "x", "domain": ".youthall.com"}, {"name": "y", "domain": "notlinkedin.com"}]
        self.cleared = []

    async def cookies(self):
        return list(self.jar)

    async def clear_cookies(self, domain=None):
        self.cleared.append(domain)
        self.jar = [c for c in self.jar if not domain.search(c["domain"].lstrip("."))]


def test_drop_script_dry_and_apply(multiuser):
    from app.config import settings
    from app.jobs import sources
    from app.platform import tenancy
    from app.platform.settings import get_setting, set_setting
    from scripts import drop_linkedin_server_session as drop

    tenancy.init_shared()
    with tenancy.shared_connect() as c:
        cols = [r[1] for r in c.execute("PRAGMA table_info(users)")]
        vals = {"id": 7, "email": "d@example.com", "name": "Deniz", "password_hash": "x", "role": "user",
                "created_at": "2026-01-01"}
        use = [k for k in vals if k in cols]
        c.execute(f"INSERT INTO users ({','.join(use)}) VALUES ({','.join('?' * len(use))})", [vals[k] for k in use])
    ctx = FakeBrowserCtx()

    @asynccontextmanager
    async def factory():
        yield ctx

    with tenancy.use_user(7):
        asyncio.run(tenancy.init_user_storage())
        sources.update_source(settings.DATA_DIR, "linkedin", {"enabled": True})
        for k in drop.STATE_KEYS:
            set_setting(k, {"linkedin": "x", "youthall": "y"})
    dry = asyncio.run(drop.run(False, user=7, session_factory=factory))
    assert dry == {7: {"cookies": 2, "state_keys": 4, "source_disabled": 1}}
    assert ctx.cleared == [] and len(ctx.jar) == 4
    res = asyncio.run(drop.run(True, user=7, session_factory=factory))
    assert res == dry
    assert [c["name"] for c in ctx.jar] == ["x", "y"]
    with tenancy.use_user(7):
        assert all(get_setting(k, {}) == {"youthall": "y"} for k in drop.STATE_KEYS)
        assert next(s for s in sources.load_sources(settings.DATA_DIR)["sources"] if s["id"] == "linkedin")["enabled"] is False
    # idempotent
    assert asyncio.run(drop.run(True, user=7, session_factory=factory)) == {7: {"cookies": 0, "state_keys": 0, "source_disabled": 0}}


# --- outreach: davet taslağı yok, onaylı davet düzgün düşer --------------------------------------

def test_outreach_no_invites_and_approved_invite_fails(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.outreach import drafts, routes, sender, store
    from app.platform.db import set_db_path

    set_db_path(str(tmp_path / "t.db"))
    try:
        store.init()
        job = SimpleNamespace(id="j1", title="Backend", company="Örnek", url="https://www.linkedin.com/jobs/view/123456789",
                              ai_eval={"score": 90, "decision": "apply"}, ats_score=90, description="", lang="tr")

        async def find(j):
            return {"contacts": [{"kind": "hiring_team", "name": "Ece", "title": "İK", "profile_url":
                                  "https://www.linkedin.com/in/ece/", "email": "", "website": "", "tk_company_id": "",
                                  "source": "linkedin_job"}], "notes": []}

        async def no_ai(*a, **k):
            raise AssertionError("davet notu yazılmamalı")
        out = asyncio.run(drafts.draft_for_job(job, force=True, find=find, run_task=no_ai, outbox_dir=tmp_path))
        assert "LinkedIn davetleri şimdilik kapalı" in " ".join(out["skipped"])
        assert [i for i in store.list_items() if i["type"] == "linkedin_invite"] == []
        # eski kuyruktan kalan davet
        iid = store.create_item({"type": "linkedin_invite", "company": "F", "profile_url": "https://www.linkedin.com/in/p/",
                                 "body": "Merhaba", "dedupe_key": "invite:p"})
        monkeypatch.setattr(sender, "kick", lambda: None)
        app = FastAPI()
        app.include_router(routes.router, prefix="/api")
        r = TestClient(app).post("/api/queue/approve", json={"ids": [iid]}).json()
        assert r["queued"] == 0 and "LinkedIn davetleri şimdilik kapalı" in r["rejected"][0]["reason"]
        # önceden onaylanmış: tarayıcı açılmadan failed
        store.transition(iid, "draft", "approved")

        def no_driver():
            raise AssertionError("tarayıcı açılmamalı")
        it = asyncio.run(sender.send_invite_item(iid, driver_factory=no_driver))
        assert it["status"] == "failed" and "şimdilik kapalı" in it["error"]
    finally:
        set_db_path(None)


# --- 2) Arama planı -----------------------------------------------------------------------------

def test_plan_get_put_validation_and_isolation(app_client):
    c = app_client
    a, b = _two_users(c)
    ha, hb = _h(a["token"]), _h(b["token"])
    empty = c.get("/api/search-plan", headers=ha).json()
    assert empty["keywords"] == [] and empty["source"] is None and empty["stale"] is False
    for bad in ({**PLAN, "keywords": []}, {**PLAN, "keywords": ["  "]},
                {**PLAN, "places": [{"name": "X", "mode": "hybrid"}]}, {**PLAN, "levels": ["senior"]},
                {**PLAN, "keywords": [f"k{i}" for i in range(9)]},
                {**PLAN, "places": [{"name": f"Y{i}", "mode": "any"} for i in range(7)]},
                {**PLAN, "posted_within_days": 0}):
        r = c.put("/api/search-plan", json=bad, headers=ha)
        assert r.status_code == 400, bad
    r = c.put("/api/search-plan", json=PLAN, headers=ha)
    assert r.status_code == 200
    got = c.get("/api/search-plan", headers=ha).json()
    assert got["keywords"] == PLAN["keywords"] and got["places"] == PLAN["places"] and got["source"] == "user"
    assert got["levels"] == ["entry", "junior"] and got["posted_within_days"] == 7 and got["updated_at"]
    assert c.get("/api/search-plan", headers=hb).json()["keywords"] == []
    assert c.get("/api/search-plan").status_code == 401
    # Arama Profili kaydedilince plan eski
    assert c.put("/api/profile/prompt", json={"text": PROFILE}, headers=ha).status_code == 200
    assert c.get("/api/search-plan", headers=ha).json()["stale"] is True
    assert c.get("/api/search-plan", headers=hb).json()["stale"] is False


def test_suggest_409_without_provider_and_with_fake(app_client, monkeypatch):
    c = app_client
    a, b = _two_users(c)
    ha = _h(a["token"])
    c.put("/api/profile/prompt", json={"text": PROFILE}, headers=ha)
    r = c.post("/api/search-plan/suggest", headers=ha)
    assert r.status_code == 409 and "sağlayıcı" in r.json()["detail"]
    resp = {"keywords": ["backend developer", "yazılım geliştirici", "golang", "", *[f"ek{i}" for i in range(8)]],
            "places": [{"name": "Örnekşehir", "mode": "office"}, {"name": "Türkiye", "mode": "remote"},
                       *[{"name": f"Şehir{i}", "mode": "any"} for i in range(6)]],
            "levels": ["entry", "junior"], "posted_within_days": 7}
    prov = _fake_ai(monkeypatch, json.dumps(resp, ensure_ascii=False))
    r = c.post("/api/search-plan/suggest", headers=ha)
    assert r.status_code == 200, r.text
    plan = r.json()
    assert plan["source"] == "ai" and plan["stale"] is False
    assert len(plan["keywords"]) == 8 and plan["keywords"][:3] == ["backend developer", "yazılım geliştirici", "golang"]
    assert len(plan["places"]) == 6 and plan["places"][1] == {"name": "Türkiye", "mode": "remote"}
    assert PROFILE in prov.calls[0]["system"]  # Arama Profili sistem mesajında
    assert c.get("/api/search-plan", headers=ha).json()["keywords"] == plan["keywords"]
    assert c.get("/api/search-plan", headers=_h(b["token"])).json()["keywords"] == []
    # geçersiz JSON şeması -> 502, plan bozulmaz
    _fake_ai(monkeypatch, json.dumps({"keywords": "tek"}))
    assert c.post("/api/search-plan/suggest", headers=ha).status_code == 502
    assert c.get("/api/search-plan", headers=ha).json()["keywords"] == plan["keywords"]


def test_suggest_empty_profile_409(app_client, monkeypatch):
    c = app_client
    a, _ = _two_users(c)
    _fake_ai(monkeypatch, "{}")
    r = c.post("/api/search-plan/suggest", headers=_h(a["token"]))
    assert r.status_code == 409 and "Arama Profili" in r.json()["detail"]


# --- 3) Telefon adresleri ve ingest --------------------------------------------------------------

def test_phone_urls_params():
    plan = sp.normalize(PLAN, "user")
    out = {x["site"]: x for x in sp.phone_urls(plan)}
    li, ind = out["linkedin"], out["indeed"]
    assert li["detail_url_template"] == "https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{id}"
    assert len(li["urls"]) == 6 and len(ind["urls"]) == 6
    assert all(u.startswith("https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search?") for u in li["urls"])
    qs = [_qs(u) for u in li["urls"]]
    assert {q["keywords"] for q in qs} == set(PLAN["keywords"])
    assert all(q["f_E"] == "2,3" and q["f_TPR"] == "r604800" and q["start"] == "0" for q in qs)
    remote = [q for q in qs if q["location"] == "Turkey"]
    office = [q for q in qs if q["location"] == "Ornekşehir".replace("ş", "s")]
    assert remote and all(q["f_WT"] == "2" for q in remote) and all("f_WT" not in q for q in office)
    iq = [_qs(u) for u in ind["urls"]]
    assert all(u.startswith("https://tr.indeed.com/jobs?") for u in ind["urls"])
    assert {q.get("l") for q in iq} == {"Örnekşehir", None} and all(q["sort"] == "date" for q in iq)
    # sınır: 8 x 6 = 48 çift -> en çok 12, her kelime ve yer temsil edilir
    big = sp.normalize({"keywords": [f"k{i}" for i in range(8)],
                        "places": [{"name": f"Y{i}", "mode": "any"} for i in range(6)]}, "user")
    out = {x["site"]: x for x in sp.phone_urls(big)}
    assert len(out["linkedin"]["urls"]) == 12 and len(out["indeed"]["urls"]) == 12
    qs = [_qs(u) for u in out["linkedin"]["urls"]]
    assert {q["keywords"] for q in qs} == {f"k{i}" for i in range(8)} and {q["location"] for q in qs} == {f"Y{i}" for i in range(6)}
    assert all("f_E" not in q and "f_TPR" not in q for q in qs)


def test_phone_sources_plan_and_fallback(app_client):
    c = app_client
    a, b = _two_users(c)
    ha, hb = _h(a["token"]), _h(b["token"])
    from tests.test_live_check import _waiting_run
    _waiting_run(a["user"]["id"])
    old = c.get("/api/jobs/phone-sources", headers=ha).json()
    assert [x["site"] for x in old] == ["indeed"]  # plan yok: eski davranış
    c.put("/api/search-plan", json=PLAN, headers=ha)
    new = c.get("/api/jobs/phone-sources", headers=ha).json()
    assert [x["site"] for x in new] == ["linkedin", "indeed"]
    assert new[0]["max_per_url"] == 20 and "detail_url_template" in new[0]
    assert c.get("/api/jobs/phone-sources", headers=hb).json() == []  # B'nin bekleyen çalışması yok


def _li(i, **kw):
    d = {"external_id": f"{4000000000 + i}", "title": f"Backend Developer {i}", "company": "Örnek AŞ",
         "location": "Örnekşehir, Türkiye", "url": f"https://tr.linkedin.com/jobs/view/backend-{4000000000 + i}?trk=x",
         "description": "Python ve Go bilen yeni mezun backend geliştirici aranıyor."}
    d.update(kw)
    return d


def test_ingest_linkedin_prefilter_activity_status(app_client):
    c = app_client
    a, b = _two_users(c)
    ha, hb = _h(a["token"]), _h(b["token"])
    body = {"site": "linkedin", "jobs": [_li(1), _li(2), _li(3, url="https://evil.example.com/jobs/view/1"),
                                         _li(4, external_id="abc"),
                                         _li(5, location="New York", description="Must reside in the United States.")]}
    r = c.post("/api/jobs/ingest", json=body, headers=ha)
    assert r.status_code == 200 and r.json() == {"received": 5, "created": 3, "updated": 0, "skipped": 2}
    jobs = {j["external_id"]: j for j in c.get("/api/jobs/?source=linkedin_phone", headers=ha).json()["jobs"]}
    j1 = jobs["4000000001"]
    assert j1["url"] == j1["apply_url"] == "https://www.linkedin.com/jobs/view/4000000001"
    assert jobs["4000000005"]["status"] == "skipped"  # ön süzgeç
    assert c.get("/api/jobs/?source=linkedin_phone", headers=hb).json()["total"] == 0
    c.post("/api/jobs/ingest", headers=ha, json={"site": "indeed", "jobs": [
        {"external_id": "jk1", "title": "Backend Developer", "url": "https://tr.indeed.com/viewjob?jk=jk1"}]})
    items = c.get("/api/activity/today", headers=ha).json()["items"]
    col = [i for i in items if i["kind"] == "collected"]
    assert col and col[0]["text"] == "LinkedIn'den 3, Indeed'den 1 ilan geldi"
    assert not [i for i in c.get("/api/activity/today", headers=hb).json()["items"] if i["kind"] == "collected"]
    st = {x["site"]: x for x in c.get("/api/live/sites/status", headers=ha).json()}
    assert st["linkedin"]["last_collect"]["found"] == 3 and st["linkedin"]["last_collect"]["new"] == 3
    assert st["linkedin"]["last_collect"]["at"] and st["indeed"]["last_collect"]["new"] == 1
    assert st["youthall"]["last_collect"] is None
    assert {x["site"]: x for x in c.get("/api/live/sites/status", headers=hb).json()}["linkedin"]["last_collect"] is None


def test_ablative_and_text():
    from app.platform.activity import ablative, collected_text

    assert ablative("LinkedIn") == "LinkedIn'den" and ablative("Indeed") == "Indeed'den"
    assert ablative("RemoteOK") == "RemoteOK'tan" and ablative("Kariyer.net") == "Kariyer.net'ten"
    assert ablative("Youthall") == "Youthall'dan"
    assert collected_text({"Indeed": 8, "LinkedIn": 12, "X": 0}) == "LinkedIn'den 12, Indeed'den 8 ilan geldi"
    assert collected_text({"X": 0}) == ""


def test_indeed_only_turkey_places():
    assert "l=European" not in (sp.indeed_url("python", {"name": "Türkiye", "mode": "remote"}) or "")
    assert sp.indeed_url("python", {"name": "European Union", "mode": "remote"}) is None
    u = sp.indeed_url("python", {"name": "Türkiye", "mode": "remote"})
    assert _qs(u) == {"q": "python", "sort": "date"}
    assert _qs(sp.indeed_url("python", {"name": "İzmir", "mode": "office"}))["l"] == "İzmir"
    plan = sp.normalize({"keywords": ["a"], "places": [
        {"name": "İzmir", "mode": "office"}, {"name": "Isparta", "mode": "office"},
        {"name": "Türkiye", "mode": "remote"}, {"name": "European Union", "mode": "remote"}]}, "user")
    ind = {x["site"]: x for x in sp.phone_urls(plan)}["indeed"]["urls"]
    assert len(ind) == 3 and all("European" not in u for u in ind)


# --- LinkedIn yer adı ASCII + seviye ön süzgeci ------------------------------------------------------

def test_linkedin_location_ascii_and_indeed_unchanged():
    assert sp.linkedin_location("İzmir") == "Izmir"
    assert sp.linkedin_location("Türkiye") == "Turkey"
    assert sp.linkedin_location("İstanbul") == "Istanbul"
    assert sp.linkedin_location("Isparta") == "Isparta"
    assert sp.linkedin_location("Şanlıurfa") == "Sanliurfa"
    plan = {"keywords": ["go"], "levels": [], "posted_within_days": None,
            "places": [{"name": "İzmir", "mode": "office"}, {"name": "Türkiye", "mode": "remote"}]}
    out = {u["site"]: u["urls"] for u in sp.phone_urls(plan)}
    assert {_qs(u)["location"] for u in out["linkedin"]} == {"Izmir", "Turkey"}
    assert any(_qs(u).get("l") == "İzmir" for u in out["indeed"])


def _jobs(*titles):
    from app.jobs.models import JobPosting
    return [JobPosting(id=f"x{i}", external_id=f"x{i}", source="t", title=t, company="C", url=f"https://e.com/{i}")
            for i, t in enumerate(titles)]


SENIORS = ["Senior Backend Engineer", "Sr. Developer", "Team Lead", "Kıdemli Yazılım Geliştirici"]
KEEP = ["Backend Developer", "Junior Engineer", "Yazılım Uzmanı"]


def test_level_prefilter():
    from app.jobs.prefilter import apply_prefilter, is_prefilter_eval
    out = apply_prefilter(_jobs(*SENIORS, *KEEP), plan={"levels": ["entry", "junior"]})
    for j in out[:4]:
        assert j.status.value == "skipped" and is_prefilter_eval(j.ai_eval)
        assert j.ai_eval["reason"].startswith("Seviye: ")
    assert all(j.status.value == "new" for j in out[4:])
    for plan in (None, {"levels": []}, {"levels": ["junior", "mid"]}):
        res = apply_prefilter(_jobs(*SENIORS), plan=plan if plan is not None else {})
        assert all(j.status.value == "new" for j in res)


def test_level_prefilter_two_users_isolated_via_ingest(app_client):
    c = app_client
    a, b = _two_users(c)
    ha, hb = _h(a["token"]), _h(b["token"])
    assert c.put("/api/search-plan", json={**PLAN, "levels": ["junior"]}, headers=ha).status_code == 200
    jobs = [{"external_id": str(4000000100 + i), "title": t,
             "url": f"https://www.linkedin.com/jobs/view/{4000000100 + i}"}
            for i, t in enumerate(["Senior Backend Engineer", "Backend Developer"])]
    for h in (ha, hb):
        assert c.post("/api/jobs/ingest", json={"site": "linkedin", "jobs": jobs}, headers=h).status_code == 200
    def st(h):
        return {j["title"]: j["status"] for j in c.get("/api/jobs/?source=linkedin_phone", headers=h).json()["jobs"]}
    assert st(ha) == {"Senior Backend Engineer": "skipped", "Backend Developer": "new"}
    assert st(hb) == {"Senior Backend Engineer": "new", "Backend Developer": "new"}
    assert c.get("/api/activity/today", headers=ha).json()["prefiltered"] == 1
    assert c.get("/api/activity/today", headers=hb).json()["prefiltered"] == 0
