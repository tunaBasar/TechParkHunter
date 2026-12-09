"""Alarm ayrıştırma (CTA başlık reddi), ön süzgeç, Kariyer.net zenginleştirme ve onarım betiği.
Tüm veriler sahtedir; ağa çıkılmaz."""

from __future__ import annotations

import asyncio
import email
import json
from email import policy
from pathlib import Path

import pytest

from app.alerts import enrich, parser
from app.alerts.service import fetch_alert_jobs, skeleton
from app.jobs import prefilter
from app.jobs.models import JobPosting, JobStore
from app.platform import tenancy
from tests.test_tenancy import multiuser  # noqa: F401

FIX = Path(__file__).parent / "fixtures" / "alerts"


def _eml(name):
    return email.message_from_bytes((FIX / name).read_bytes(), policy=policy.default)


@pytest.mark.parametrize("text", ["İlanı görüntüle", "View job", "Başvur", "Detayları gör", "Apply now",
                                  "Hemen başvur", "Detaylar", ""])
def test_cta_is_not_a_title(text):
    assert parser.is_cta(text)


@pytest.mark.parametrize("text", ["Backend Developer", "Yazılım Uzmanı", "Başvuru Uzmanı", "Veri Analisti"])
def test_real_titles_pass(text):
    assert not parser.is_cta(text)


def test_indeed_cta_anchor_uses_card_title_company_location():
    links = {l.external_id: l for l in parser.analyze(_eml("indeed_cta.eml")).links}
    a = links["a1b2c3d4e5f60011"]
    assert (a.title, a.company, a.location) == ("Backend Geliştirici", "Örnek Yazılım A.Ş.", "İzmir")
    b = links["a1b2c3d4e5f60022"]  # başlık yok, ilk metin başlık sayılır ama CTA asla değil
    assert not parser.is_cta(b.title)
    assert links["a1b2c3d4e5f60033"].title == ""  # yalnız CTA: başlık yok


def test_kariyernet_card_fields_and_cta_rejected():
    links = {l.external_id: l for l in parser.analyze(_eml("kariyernet_cards.eml")).links}
    a = links["7654321"]
    assert (a.title, a.company, a.location) == ("Yazılım Uzmanı", "Örnek Bilişim A.Ş.", "İzmir (Hibrit)")
    assert links["1112223"].title == ""


def test_existing_fixtures_unchanged():
    ids = [l.title for l in parser.analyze(_eml("kariyernet_alert.eml")).links]
    assert ids == ["Backend Developer", "Yazılım Uzmanı"]


def test_untitled_job_not_saved():
    links = parser.analyze(_eml("indeed_cta.eml")).links
    assert skeleton([l for l in links if l.external_id.endswith("33")][0]).title == "(başlık alınamadı)"

    async def getter(url):
        return "<html></html>"
    jobs = asyncio.run(fetch_alert_jobs(links, page_getter=getter))
    assert {j.external_id for j in jobs} == {"a1b2c3d4e5f60011", "a1b2c3d4e5f60022"}


# --- Ön süzgeç ---

def _job(title="Engineer", desc="", loc="", **kw):
    return JobPosting(source="weworkremotely", external_id=kw.pop("eid", title + desc[:8]), url="https://x.test/1",
                      title=title, description=desc, location=loc, **kw)


@pytest.mark.parametrize("title,desc,loc", [
    ("Backend Engineer (US Only)", "", ""),
    ("Dev", "We are hiring.", "USA Only"),
    ("Dev", "Remote - Canada Only role.", ""),
    ("Dev", "UK only please.", ""),
    ("Dev", "Candidates must reside in the United States.", ""),
    ("Dev", "This position is only open to candidates residing in Canada.", ""),
])
def test_prefilter_restricted(title, desc, loc):
    assert prefilter.check(_job(title, desc, loc), prefilter.DEFAULT_ALLOWED)


@pytest.mark.parametrize("title,desc,loc", [
    ("Backend Engineer", "Work from anywhere. Great team.", "Worldwide"),
    ("Dev", "Remote, must reside in Türkiye or Europe.", ""),
    ("Dev", "Remote role, apply now. Online only interviews.", "Remote"),
    ("Dev", "Europe only.", ""),
    ("Dev", "US only, but Anywhere in Worldwide time zones ok.", "Worldwide"),
    ("Dev", "Salary depends on the market.", ""),
])
def test_prefilter_unrestricted_or_uncertain(title, desc, loc):
    assert prefilter.check(_job(title, desc, loc), prefilter.DEFAULT_ALLOWED) is None


def test_prefilter_allowed_regions_come_from_setting_not_code():
    j = _job("Dev (Canada Only)")
    assert prefilter.check(j, ["Canada"]) is None
    assert prefilter.check(j, ["Türkiye"])


def test_apply_prefilter_marks_skipped_with_reason():
    out = prefilter.apply_prefilter([_job("Dev (US Only)", eid="1"), _job("Dev", eid="2")],
                                    prefilter.DEFAULT_ALLOWED)
    assert out[0].status.value == "skipped" and out[0].ai_eval["decision"] == "skip" \
        and "US" in out[0].ai_eval["reason"] and out[0].ai_eval["prefilter"]
    assert out[1].status.value == "new" and not out[1].ai_eval


# --- Kariyer.net zenginleştirme ---

_ROBOTS = b"User-agent: *\nDisallow: /profil\nDisallow: /ozgecmis/*\n"
_PAGE = ("<html><script type='application/ld+json'>" + json.dumps({
    "@type": "JobPosting", "title": "Veri Analisti", "description": "<p>" + "Sorumluluklar listesi. " * 8 + "</p>",
    "hiringOrganization": {"name": "Sahte Veri A.Ş."},
    "jobLocation": {"address": {"addressLocality": "İzmir", "addressCountry": "TR"}}}) + "</script></html>").encode()


def _fake_fetch(calls, robots=_ROBOTS):
    def f(url, timeout=15):
        calls.append(url)
        return robots if url.endswith("robots.txt") else _PAGE
    return f


def _kjob(title="(başlık alınamadı)"):
    return JobPosting(source="kariyernet", external_id="1112223", title=title,
                      url="https://www.kariyer.net/is-ilani/deneme-sirketi-veri-analisti-1112223")


def test_enrich_kariyernet_single_request(monkeypatch):
    calls = []
    enrich.reset()
    monkeypatch.setattr(enrich, "fetch", _fake_fetch(calls))
    monkeypatch.setattr(enrich, "MIN_INTERVAL", 0)
    out = enrich.enrich_kariyernet(_kjob())
    assert (out.title, out.company, out.location) == ("Veri Analisti", "Sahte Veri A.Ş.", "İzmir, TR")
    assert len(out.description) > 80
    assert [c for c in calls if not c.endswith("robots.txt")] == [_kjob().url]


def test_enrich_respects_robots_and_fails_closed(monkeypatch):
    for robots in (b"User-agent: *\nDisallow: /is-ilani/\n", None):
        calls = []
        enrich.reset()
        monkeypatch.setattr(enrich, "fetch", lambda url, timeout=15, r=robots, c=calls: (c.append(url), r if url.endswith("robots.txt") else _PAGE)[1])
        monkeypatch.setattr(enrich, "MIN_INTERVAL", 0)
        out = enrich.enrich_kariyernet(_kjob())
        assert out.description == "" and calls == ["https://www.kariyer.net/robots.txt"]


def test_enrich_ignores_other_sources_and_hosts(monkeypatch):
    monkeypatch.setattr(enrich, "fetch", lambda *a, **k: pytest.fail("ağ"))
    enrich.reset()
    j = _kjob().model_copy(update={"source": "indeed"})
    assert enrich.enrich_kariyernet(j) is j


# --- Onarım betiği ---

def _seed(jobs):
    from app.config import settings

    async def go():
        store = JobStore(settings.DATABASE_URL)
        await store.init()
        await store.upsert(jobs)
        return store
    return asyncio.run(go())


def _rows(store):
    return {j.id: j for j in asyncio.run(store.list(limit=100))[0]}


def _bad_set():
    return [
        JobPosting(source="indeed", external_id="i1", url="https://tr.indeed.com/viewjob?jk=i1", title="İlanı görüntüle"),
        _kjob("İlanı görüntüle"),
        JobPosting(source="weworkremotely", external_id="w1", url="https://x.test/w1", title="Dev (US Only)"),
        JobPosting(source="weworkremotely", external_id="w2", url="https://x.test/w2", title="Dev", description="Worldwide"),
    ]


def test_repair_dry_run_then_apply_idempotent(tmp_path, monkeypatch):
    from app.config import settings
    from scripts import repair_jobs

    monkeypatch.setattr(settings, "DATABASE_URL", str(tmp_path / "t.db"))
    store = _seed(_bad_set())
    calls = []
    enricher = lambda j: (calls.append(j.id), enrich_stub(j))[1]  # noqa: E731

    def enrich_stub(j):
        return j.model_copy(update={"title": "Veri Analisti", "company": "Sahte Veri A.Ş.",
                                    "description": "Uzun açıklama " * 10})

    dry = asyncio.run(repair_jobs.run_user(30, False, enricher))
    assert dry["bad_title"] == 2 and dry["region_filtered"] == 1 and calls == []
    assert all(j.status.value == "new" for j in _rows(store).values())

    rep = asyncio.run(repair_jobs.run_user(30, True, enricher))
    rows = _rows(store)
    assert rep["title_fixed"] == 1 and rep["enriched"] == 1 and rep["hidden_no_title"] == 1
    k = rows[_kjob().id]
    assert (k.title, k.company) == ("Veri Analisti", "Sahte Veri A.Ş.") and k.status.value == "new"
    assert rows[[i for i in rows if i.startswith("indeed")][0]].status.value == "skipped"
    w = [j for j in rows.values() if j.external_id == "w1"][0]
    assert w.status.value == "skipped" and w.ai_eval["prefilter"] and "US" in w.ai_eval["reason"]
    assert [j for j in rows.values() if j.external_id == "w2"][0].status.value == "new"

    again = asyncio.run(repair_jobs.run_user(30, True, enricher))
    assert (again["bad_title"], again["region_filtered"], again["hidden_no_title"], again["enriched"]) == (0, 0, 0, 0)


def test_repair_two_users_isolated(multiuser, monkeypatch):
    from app.config import settings
    from scripts import repair_jobs

    async def seed(uid, jobs):
        with tenancy.use_user(uid):
            tenancy.user_dir(uid).mkdir(parents=True, exist_ok=True)
            s = JobStore(settings.DATABASE_URL)
            await s.init()
            await s.upsert(jobs)

    def mk(eid):
        return JobPosting(source="weworkremotely", external_id=eid, url=f"https://x.test/{eid}", title="Dev (US Only)")

    async def go():
        await seed(1, [mk("a")])
        await seed(2, [mk("b")])
        with tenancy.use_user(1):
            await repair_jobs.run_user(30, True, lambda j: j)
        out = {}
        for uid in (1, 2):
            with tenancy.use_user(uid):
                out[uid] = [j.status.value for j in (await JobStore(settings.DATABASE_URL).list())[0]]
        return out
    assert asyncio.run(go()) == {1: ["skipped"], 2: ["new"]}
