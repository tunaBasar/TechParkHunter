"""Başvuru adresi çözümü (fixture), backfill, mojibake, otomatik paket, activity/today."""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.jobs import apply_resolve as ar
from app.jobs.models import JobPosting, JobStore
from app.jobs.textfix import fix_mojibake

FX = Path(__file__).parent / "fixtures" / "apply_resolve"


def read(n):
    return (FX / n).read_bytes()


def job(**kw):
    base = dict(source="x", external_id="1", url="https://weworkremotely.com/remote-jobs/gitlab-x",
                title="Associate Backend Engineer", company="GitLab",
                apply_url="https://weworkremotely.com/remote-jobs/gitlab-x")
    base.update(kw)
    return JobPosting(**base)


def fake_fetch(mapping):
    def f(url, *a, **k):
        for key, name in mapping.items():
            if key in url:
                return read(name)
        return None
    return f


def run(c):
    return asyncio.run(c)


# --- apply_url çözümü ------------------------------------------------------------------

def test_wwr_locked_page_falls_back_to_greenhouse_board(monkeypatch):
    monkeypatch.setattr(ar, "fetch", fake_fetch({"weworkremotely.com": "wwr_locked.html",
                                                 "boards/gitlab/jobs": "gitlab_greenhouse.json"}))
    url = run(ar.resolve_apply_url(job(), delay=0))
    assert url == "https://job-boards.greenhouse.io/gitlab/jobs/8955474002"


def test_wwr_unlocked_page_link(monkeypatch):
    monkeypatch.setattr(ar, "fetch", fake_fetch({"weworkremotely.com": "wwr_unlocked.html"}))
    assert run(ar.resolve_apply_url(job(company="ExampleCo"), delay=0)).startswith(
        "https://job-boards.greenhouse.io/exampleco/jobs/4455667788")


def test_remoteok_board_lookup_and_unresolved_keeps_old(monkeypatch):
    j = job(url="https://remoteOK.com/remote-jobs/remote-x-1", apply_url="https://remoteOK.com/remote-jobs/remote-x-1")
    monkeypatch.setattr(ar, "fetch", fake_fetch({"remoteOK.com": "remoteok_job.html",
                                                 "boards/gitlab/jobs": "gitlab_greenhouse.json"}))
    assert run(ar.resolve_apply_url(j, delay=0)) == "https://job-boards.greenhouse.io/gitlab/jobs/8955474002"
    monkeypatch.setattr(ar, "fetch", fake_fetch({"remoteOK.com": "remoteok_job.html"}))
    assert run(ar.resolve_apply_url(j, delay=0)) is None  # çözülemedi: eski değer çağıranda kalır


def test_jobgether_apply_url_from_page(monkeypatch):
    j = job(url="https://jobgether.com/offer/abc-senior", apply_url="https://jobgether.com/offer/abc-senior",
            company="Deel")
    monkeypatch.setattr(ar, "fetch", fake_fetch({"jobgether.com": "jobgether_offer.html"}))
    url = run(ar.resolve_apply_url(j, delay=0))
    assert url.startswith("https://jobs.deel.com/deel/job-details/") and "&#38;" not in url


def test_resolved_and_foreign_jobs_untouched(monkeypatch):
    monkeypatch.setattr(ar, "fetch", lambda *a, **k: pytest.fail("ağ çağrısı olmamalı"))
    assert run(ar.resolve_apply_url(job(apply_url="https://boards.greenhouse.io/a/jobs/1"), delay=0)) \
        == "https://boards.greenhouse.io/a/jobs/1"
    assert run(ar.resolve_apply_url(job(url="https://example.com/x"), delay=0)) is None
    assert not ar.eligible(job(url="https://example.com/x"))


def test_fetch_size_limit():
    class R:
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def read(self, n): return b"x" * n
    import urllib.request
    orig = urllib.request.urlopen
    urllib.request.urlopen = lambda *a, **k: R()
    try:
        from importlib import reload
        real = reload(ar).fetch
        assert real("https://e.test", max_bytes=10) is None
    finally:
        urllib.request.urlopen = orig
        reload(ar)


# --- mojibake --------------------------------------------------------------------------

@pytest.mark.parametrize("bad,good", [
    ("Engineering Manager â\x80\x93 Backend", "Engineering Manager – Backend"),
    ("Engineering Manager â€“ Backend", "Engineering Manager – Backend"),
    ("Ä°stanbul Ã¼niversitesi", "İstanbul üniversitesi"),
    ("Senior Engineer – Backend", "Senior Engineer – Backend"),
    ("Şirket ve çalışma", "Şirket ve çalışma"),
    ("", ""),
])
def test_fix_mojibake(bad, good):
    assert fix_mojibake(bad) == good


def test_remoteok_collector_fixes_mojibake(monkeypatch):
    from app.jobs import sources

    item = {"id": "9", "position": "Backend Engineer â\x80\x93 Platform", "company": "Acme", "tags": ["backend"],
            "url": "https://remoteok.com/remote-jobs/9", "description": "<p>Ã¼</p>"}

    async def fake(url):
        return json.dumps([{"legal": "x"}, item]).encode()
    monkeypatch.setattr(sources, "fetch_shared", fake)
    out = run(sources.collect_remoteok({"id": "remoteok", "tags": ["backend"]}, sources.DEFAULT_SOURCES))
    assert out[0].title == "Backend Engineer – Platform" and out[0].description == "ü"


# --- backfill -------------------------------------------------------------------------

@pytest.fixture
def jobs_db(tmp_path, monkeypatch):
    from app.config import settings
    from app.platform import db as platform_db

    path = str(tmp_path / "t.db")
    platform_db.set_db_path(path)
    monkeypatch.setattr(settings, "DATABASE_URL", path)
    store = JobStore(path)
    run(store.init())
    yield store
    platform_db.set_db_path(None)


def test_backfill_dry_then_apply_idempotent(jobs_db, monkeypatch):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from scripts import backfill_apply_urls as bf

    monkeypatch.setattr(ar, "fetch", fake_fetch({"weworkremotely.com": "wwr_locked.html",
                                                 "boards/gitlab/jobs": "gitlab_greenhouse.json"}))
    j = job(external_id="a", title="Associate Backend Engineer â\x80\x93 X")
    ok = job(external_id="b", url="https://example.com/b", apply_url="https://example.com/b")
    run(jobs_db.upsert([j, ok]))
    j2 = job(external_id="c", title="Zzz Unknown")
    run(jobs_db.upsert([j2]))
    r = run(bf.run_user(10, 0, False))
    assert r["resolved"] == 0 and r["mojibake_fixed"] == 1  # başlık bozuk olduğu için eşleşmez, kuru: yazılmaz
    assert run(jobs_db.get(j.id)).title.endswith("\x93 X")
    # düzgün başlıklı ilanla gerçek çalıştırma
    run(jobs_db.upsert([job(external_id="d")]))
    dry = run(bf.run_user(10, 0, False))
    assert dry["resolved"] == 1 and run(jobs_db.get(job(external_id="d").id)).apply_url.startswith("https://weworkremotely")
    real = run(bf.run_user(10, 0, True))
    assert real["resolved"] == 1
    assert run(jobs_db.get(job(external_id="d").id)).apply_url.startswith("https://job-boards.greenhouse.io/gitlab")
    assert run(jobs_db.get(j.id)).title == "Associate Backend Engineer – X"
    again = run(bf.run_user(10, 0, True))
    assert again["resolved"] == 0 and again["mojibake_fixed"] == 0


def test_collect_keeps_resolved_url_on_recollect(jobs_db, monkeypatch):
    from app.jobs import service

    j = job(external_id="k")
    run(jobs_db.upsert([j.model_copy(update={"apply_url": "https://job-boards.greenhouse.io/gitlab/jobs/1"})]))
    out = run(service._keep_or_resolve_apply_urls(jobs_db, [j]))
    assert out[0].apply_url == "https://job-boards.greenhouse.io/gitlab/jobs/1"


# --- otomatik paket + activity -----------------------------------------------------------

@pytest.fixture
def auto(jobs_db, monkeypatch):
    from app.ai.providers.registry import ProviderRegistry
    from app.apply import packets
    from app.platform import settings as st

    reg = ProviderRegistry()
    started = []

    async def noop(pid, jb):
        return None
    monkeypatch.setattr(packets, "_generate", noop)
    monkeypatch.setattr(packets, "_store_override", jobs_db)
    monkeypatch.setattr(packets, "_hook_registered", True)
    e = type("E", (), {})()
    e.store, e.reg, e.packets, e.st = jobs_db, reg, packets, st
    e.started = started

    def provide():
        rec = reg.add_record("anthropic", "cli", "Claude")
        reg.set_routing({"evaluate": rec["id"], "cv": rec["id"]})
        reg.set_status(rec["id"], "ok")
        from app.ai.providers import registry
        monkeypatch.setattr(registry, "get_registry", lambda: reg)
        return rec
    e.provide = provide
    return e


def mkjob(store, n, decision="apply", score=80, company=None, status="new"):
    j = JobPosting(source="manual", external_id=str(n), url=f"https://x.test/{n}", title=f"Backend {n}",
                   company=company or f"Firma{n}", ats_score=score, status=status,
                   ai_eval={"decision": decision, "score": score,
                            "evaluated_at": datetime.now(timezone.utc).isoformat()})
    run(store.upsert([j]))
    return j


def test_auto_packet_no_provider_does_nothing(auto):
    from app.apply.auto_packet import run_auto_packets
    mkjob(auto.store, 1)
    r = run(run_auto_packets(auto.store))
    assert r["started"] == 0 and auto.packets.list_packets() == []


def test_auto_packet_limit_zero_and_cap(auto):
    from app.apply import auto_packet as ap
    auto.provide()
    for i in range(8):
        mkjob(auto.store, i)
    auto.st.set_setting("auto_packet_daily_limit", 0)
    assert run(ap.run_auto_packets(auto.store))["started"] == 0
    auto.st.set_setting("auto_packet_daily_limit", 3)
    assert run(ap.run_auto_packets(auto.store))["started"] == 3
    assert run(ap.run_auto_packets(auto.store))["started"] == 0  # günlük sınır doldu
    assert len(auto.packets.list_packets()) == 3
    assert ap.clamp_limit(999) == 20 and ap.clamp_limit(-1) == 0 and ap.clamp_limit("x") == 5


def test_auto_packet_skips_applied_skip_decision_and_same_company(auto):
    from app.apply import auto_packet as ap
    from app.platform import applications
    auto.provide()
    mkjob(auto.store, 1, status="applied")
    mkjob(auto.store, 2, decision="skip", score=90)
    mkjob(auto.store, 3, company="Acme Inc")
    applications.insert_records([{"company": "ACME", "position": "x", "channel": "form",
                                  "applied_at": "2026-12-01", "status": "başvuruldu", "source_ref": "job:old"}])
    mkjob(auto.store, 4, decision="maybe", score=75)   # eşik üstü, karar skip değil
    mkjob(auto.store, 5, decision="maybe", score=50)   # eşik altı
    r = run(ap.run_auto_packets(auto.store))
    assert r["started"] == 1
    assert [p["company"] for p in auto.packets.list_packets()] == ["Firma4"]
    assert run(ap.run_auto_packets(auto.store))["started"] == 0  # paketi olan tekrarlanmaz


def test_activity_today_shape_and_texts(auto):
    from app.apply import auto_packet as ap
    from app.platform import activity
    auto.provide()
    mkjob(auto.store, 1, company="GitLab")
    mkjob(auto.store, 2, decision="maybe", score=50)
    run(ap.run_auto_packets(auto.store))
    pk = auto.packets.list_packets()[0]
    auto.packets._update(pk["id"], status="ready")
    d = activity.today()
    assert set(d) == {"date", "provider", "evaluated", "recommended", "packets_ready", "packets_generating",
                      "applied", "pending_approvals", "last_collect_at", "items"}
    assert d["provider"] == {"label": "Claude", "ok": True}
    assert (d["evaluated"], d["recommended"], d["packets_ready"], d["packets_generating"]) == (2, 1, 1, 0)
    texts = [i["text"] for i in d["items"]]
    assert "Claude 2 ilanı değerlendirdi" in texts and "GitLab ilanı için CV hazır" in texts
    assert all({"kind", "text", "at"} <= set(i) for i in d["items"])


def test_activity_today_without_provider(auto):
    from app.platform import activity
    d = activity.today()
    assert d["provider"] is None and d["evaluated"] == 0 and d["items"] == []


def test_settings_api_clamps_limit(auto):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.platform.api import router
    app = FastAPI()
    app.include_router(router, prefix="/api")
    c = TestClient(app)
    assert c.get("/api/settings").json()["auto_packet_daily_limit"] == 5
    assert c.put("/api/settings", json={"auto_packet_daily_limit": 99}).json()["auto_packet_daily_limit"] == 20
    assert c.put("/api/settings", json={"auto_packet_daily_limit": 0}).json()["auto_packet_daily_limit"] == 0
    assert "evaluated" in c.get("/api/activity/today").json()


# --- pano eşleşmesi korumaları -----------------------------------------------------------

def _boards(monkeypatch, gh=None, lever=None, ashby=None):
    def f(url, *a, **k):
        if "weworkremotely.com" in url:
            return read("wwr_locked.html")
        for key, data in (("greenhouse", gh), ("lever.co", lever), ("ashbyhq", ashby)):
            if key in url and data is not None:
                return json.dumps(data).encode()
        return None
    monkeypatch.setattr(ar, "fetch", f)


def gh(*titles, company="GitLab"):
    return {"jobs": [{"title": t, "absolute_url": f"https://job-boards.greenhouse.io/gitlab/jobs/{i}",
                      "company_name": company} for i, t in enumerate(titles, 1)]}


def test_title_normalization_ignores_case_punctuation_region(monkeypatch):
    _boards(monkeypatch, gh=gh("Associate Backend Engineer (Remote)"))
    r = run(ar.resolve_detailed(job(title="associate backend engineer - US | Remote"), delay=0))
    assert r["source"] == "board_match" and r["board_title"] == "Associate Backend Engineer (Remote)"


def test_similar_only_title_is_not_resolved(monkeypatch):
    _boards(monkeypatch, gh=gh("Senior Associate Backend Engineer", "Associate Backend Engineer II"))
    assert run(ar.resolve_detailed(job(), delay=0)) is None


def test_duplicate_titles_are_ambiguous(monkeypatch):
    _boards(monkeypatch, gh=gh("Associate Backend Engineer", "Associate Backend Engineer"))
    assert run(ar.resolve_detailed(job(), delay=0)) is None


def test_other_company_board_rejected(monkeypatch):
    _boards(monkeypatch, gh=gh("Associate Backend Engineer", company="GitLabber Holdings"))
    assert run(ar.resolve_detailed(job(), delay=0)) is None


def test_lever_and_ashby_exact_match(monkeypatch):
    _boards(monkeypatch, lever=[{"text": "Associate Backend Engineer", "hostedUrl": "https://jobs.lever.co/gitlab/1"}])
    r = run(ar.resolve_detailed(job(), delay=0))
    assert r["url"] == "https://jobs.lever.co/gitlab/1" and r["board"] == "lever:gitlab"
    _boards(monkeypatch, ashby={"jobs": [{"title": "Associate Backend Engineer", "jobUrl": "https://jobs.ashbyhq.com/gitlab/1"}]})
    assert run(ar.resolve_detailed(job(), delay=0))["url"] == "https://jobs.ashbyhq.com/gitlab/1"


def test_source_marker_stored_and_backfill_check_line(jobs_db, monkeypatch):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from scripts import backfill_apply_urls as bf

    monkeypatch.setattr(ar, "fetch", fake_fetch({"weworkremotely.com": "wwr_locked.html",
                                                 "boards/gitlab/jobs": "gitlab_greenhouse.json"}))
    j = job(external_id="s")
    run(jobs_db.upsert([j]))
    r = run(bf.run_user(10, 0, True))
    assert r["changes"][0]["check"] == "GitLab | Associate Backend Engineer -> Associate Backend Engineer [board_match]"
    got = run(jobs_db.get(j.id))
    assert got.apply_url_source == "board_match"
    run(jobs_db.upsert([j]))  # yeniden toplama (WWR adresiyle) çözümü ve işareti ezmez
    again = run(jobs_db.get(j.id))
    assert again.apply_url == got.apply_url and again.apply_url_source == "board_match"


# --- şirket ilişkisi koruması ---------------------------------------------------------------

def test_foreign_ats_link_on_page_rejected(monkeypatch):
    monkeypatch.setattr(ar, "fetch", fake_fetch({"weworkremotely.com": "wwr_discord_toptal.html"}))
    rej = []
    j = job(company="Discord", title="Staff Software Engineer, Safety Processing")
    assert run(ar.resolve_detailed(j, delay=0, rejected=rej)) is None
    assert rej == ["jobs.lever.co"]


def test_company_domain_link_accepted(monkeypatch):
    monkeypatch.setattr(ar, "fetch", fake_fetch({"weworkremotely.com": "wwr_proxify.html"}))
    url = run(ar.resolve_apply_url(job(company="Proxify AB", title="Senior Fullstack Developer"), delay=0))
    assert url == "https://career.proxify.io/apply?utm_source=weworkremotely&utm_campaign=senior_fullstack"


def test_empty_company_resolves_nothing(monkeypatch):
    monkeypatch.setattr(ar, "fetch", fake_fetch({"weworkremotely.com": "wwr_proxify.html"}))
    assert run(ar.resolve_apply_url(job(company="", description="https://jobs.lever.co/acme/abc123"), delay=0)) is None


def test_text_link_requires_company_match(monkeypatch):
    monkeypatch.setattr(ar, "fetch", lambda *a, **k: None)
    d = "Apply: https://jobs.lever.co/toptal/abc-123 or https://jobs.lever.co/acme/def-456"
    assert run(ar.resolve_apply_url(job(company="Acme", description=d), delay=0)) == "https://jobs.lever.co/acme/def-456"
    assert run(ar.resolve_apply_url(job(company="Discord", description=d), delay=0)) is None


def test_company_related_rules():
    r = ar.company_related
    assert r("https://acme.recruitee.com/o/x", "Acme Inc") and r("https://boards.greenhouse.io/acme-corp/jobs/1", "Acme Corp")
    assert not r("https://jobs.lever.co/toptal/1", "Discord") and not r("https://www.other.com/apply", "Acme")
    assert r("https://careers.acme.co.uk/x", "Acme Ltd")


# --- kullanım sınırı ----------------------------------------------------------------------

def test_auto_packet_skipped_while_limited(auto):
    from datetime import timedelta
    from app.apply import auto_packet as ap
    rec = auto.provide()
    mkjob(auto.store, 1)
    auto.reg.set_limited(rec["id"], datetime.now(timezone.utc) + timedelta(hours=2))
    r = run(ap.run_auto_packets(auto.store))
    assert r["started"] == 0 and auto.packets.list_packets() == []


def test_activity_provider_note_limited_and_error(auto):
    from datetime import timedelta
    from app.platform import activity
    rec = auto.provide()
    until = datetime.now(timezone.utc) + timedelta(hours=2)
    auto.reg.set_limited(rec["id"], until)
    p = activity.today()["provider"]
    hhmm = until.astimezone(__import__("zoneinfo").ZoneInfo("Europe/Istanbul")).strftime("%H:%M")
    assert p["label"] == "Claude" and p["ok"] is False and p["resets_at"]
    assert p["note"] == f"Claude'un kullanım sınırı doldu, {hhmm}'da devam edecek."
    auto.reg.set_limited(rec["id"], None)
    auto.reg.set_status(rec["id"], "error", "x")
    p = activity.today()["provider"]
    assert p == {"label": "Claude", "ok": False, "note": "Claude bağlantısında sorun var."}
