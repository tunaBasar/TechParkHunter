"""LinkedIn sunucuda toplanmaz + arama planı + toplama etkinliği.

Gerçek siteye ya da gerçek yapay zekaya istek atılmaz; sağlayıcı FakeProvider, profil sahte kişi.
"""
import asyncio
import json
from urllib.parse import parse_qs, urlsplit

import pytest

from app.ai.providers.fake import FakeProvider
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
    assert c.get("/api/search-plan").status_code == 200  # yerelde giriş yok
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

def _li(i, **kw):
    d = {"external_id": f"{4000000000 + i}", "title": f"Backend Developer {i}", "company": "Örnek AŞ",
         "location": "Örnekşehir, Türkiye", "url": f"https://tr.linkedin.com/jobs/view/backend-{4000000000 + i}?trk=x",
         "description": "Python ve Go bilen yeni mezun backend geliştirici aranıyor."}
    d.update(kw)
    return d


def test_ablative_and_text():
    from app.platform.activity import ablative, collected_text

    assert ablative("LinkedIn") == "LinkedIn'den" and ablative("Indeed") == "Indeed'den"
    assert ablative("RemoteOK") == "RemoteOK'tan" and ablative("Kariyer.net") == "Kariyer.net'ten"
    assert ablative("Youthall") == "Youthall'dan"
    assert collected_text({"Indeed": 8, "LinkedIn": 12, "X": 0}) == "LinkedIn'den 12, Indeed'den 8 ilan geldi"
    assert collected_text({"X": 0}) == ""


# --- LinkedIn yer adı ASCII + seviye ön süzgeci ------------------------------------------------------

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


