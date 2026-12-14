"""Konum / ikamet / çalışma izni şartı: kalıplar (TR/EN), kullanıcının kendi verisiyle karar, puan
tavanı 15 ve Türkçe gerekçe, değerlendirme JSON'u (yeni çağrı yok), form sinyali, geri dönük
uygulama. Gerçek yapay zeka yok: sağlayıcı sahte fonksiyonla değiştirilir. Kişi sahte: Deniz Yılmaz."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from app.jobs import location_gate as lg
from app.jobs.models import JobPosting, JobStore
from tests.test_fill_b import _restore_state  # noqa: F401
from tests.test_tenancy import _h, _two_users, app_client, multiuser  # noqa: F401


def run(coro):
    return asyncio.run(coro)


def J(desc="", title="Backend Developer", location=""):
    return SimpleNamespace(title=title, location=location, description=desc, ai_eval={})


def kinds(desc, **kw):
    return [(r["kind"], r["regions"]) for r in lg.extract(J(desc, **kw))]


TR_USER = lg.build_context({"country": "Türkiye", "city": "Örnekşehir"}, {})
EV = {"score": 72, "score_version": 2, "base": 50, "decision": "apply", "reason": "+15 Python.",
      "notes": ["Uzaktan"], "breakdown": [{"points": 22, "kind": "skill", "text": "Python"}], "by": "ai"}


# --- Kalıplar ---------------------------------------------------------------------------------

@pytest.mark.parametrize("desc,want", [
    ("You must be based in the UK to apply.", [("residence", ["GB"])]),
    ("Applicants must currently reside in the United States or Canada.", [("residence", ["US", "CA"])]),
    ("This position is US only.", [("residence", ["US"])]),
    ("Remote (EU only)", [("residence", ["EU"])]),
    ("Open to candidates based in Europe.", [("residence", ["EUROPE"])]),
    ("UK residents only", [("residence", ["GB"])]),
    ("Candidates must have the right to work in Germany.", [("work_permit", ["DE"])]),
    ("You must be eligible to work in the Netherlands.", [("work_permit", ["NL"])]),
    ("We are not able to sponsor visas for this role.", [("sponsor", [])]),
    ("Adaylar İngiltere'de ikamet eden kişiler olmalıdır.", [("residence", ["GB"])]),
    ("Almanya'da çalışma izni olan adaylar", [("work_permit", ["DE"])]),
    ("Vize sponsorluğu sağlanmamaktadır.", [("sponsor", [])]),
])
def test_patterns_en_tr(desc, want):
    assert kinds(desc) == want


def test_no_false_positive_on_pronoun_and_company_hq():
    assert kinds("Join us and help us grow. Our HQ is in London.") == []
    assert kinds("Fully remote, worldwide. Work from anywhere.") == []


def test_timezone_patterns():
    r = lg.extract(J("You must work within UTC-5 to -8 hours."))
    assert r[0]["kind"] == "timezone" and (r[0]["lo"], r[0]["hi"]) == (-8, -5)
    r = lg.extract(J("Must be within 3 hours of EST."))
    assert (r[0]["lo"], r[0]["hi"]) == (-8, -2)


def test_normalize_places():
    assert lg.normalize_places("İngiltere, Almanya") == ["GB", "DE"]
    assert lg.normalize_places("İzmir") == ["TR"]
    assert lg.normalize_places("her yer") == ["WORLD"]


# --- Karar ------------------------------------------------------------------------------------

def test_user_country_does_not_meet_requirement_caps_score_turkish_reason():
    out = lg.regate(EV, J("You must be based in the UK."), TR_USER)
    assert out["score"] == 15 and out["decision"] == "skip"
    assert out["reason"] == out["gate_reason"] == "İngiltere'de yaşama şartı"
    assert out["notes"][0] == "İngiltere'de yaşama şartı" and "Uzaktan" in out["notes"]
    assert out["location_gate"]["raw_score"] == 72


def test_low_score_not_raised_to_cap():
    out = lg.regate({**EV, "score": 8, "decision": "skip"}, J("US only."), TR_USER)
    assert out["score"] == 8


def test_user_country_meets_requirement():
    uk = lg.build_context({"country": "United Kingdom"}, {})
    out = lg.regate(EV, J("You must be based in the UK."), uk)
    assert out["score"] == 72 and out["decision"] == "apply" and "gate_reason" not in out
    eu_member = lg.build_context({"country": "Almanya"}, {})
    assert lg.regate(EV, J("Remote (EU only)"), eu_member)["score"] == 72
    # Avrupa bölgesi kullanıcının ülkesini kapsıyor
    assert lg.regate(EV, J("Open to candidates based in Europe."), TR_USER)["score"] == 72


def test_work_permit_from_applicant_fields():
    ctx = lg.build_context({"country": "Türkiye", "work_permit_countries": "Almanya"}, {})
    assert lg.regate(EV, J("Right to work in Germany required."), ctx)["score"] == 72
    assert lg.regate(EV, J("Right to work in Germany required."), TR_USER)["reason"] == "Almanya'da çalışma izni şartı"


def test_open_to_relocation_warns_only():
    ctx = lg.build_context({"country": "Türkiye", "relocation_countries": "İngiltere"}, {})
    out = lg.regate(EV, J("You must be based in the UK."), ctx)
    assert out["score"] == 72 and out["decision"] == "apply"
    assert out["notes"][0] == "Uyarı: İngiltere'de yaşama şartı (taşınmaya açıksın)"
    anywhere = lg.build_context({"country": "Türkiye", "relocation_countries": "her yer"}, {})
    assert lg.regate(EV, J("US only."), anywhere)["score"] == 72
    # Arama planındaki ofis yeri de taşınmaya açıklık sayılır
    plan = {"places": [{"name": "London", "mode": "office"}]}
    assert lg.regate(EV, J("UK residents only"), lg.build_context({"country": "Türkiye"}, plan))["score"] == 72


def test_vague_requirement_only_warns():
    out = lg.regate(EV, J("You must be located in a supported region."), TR_USER)
    assert out["score"] == 72 and out["decision"] == "apply"
    assert out["notes"][0].startswith("Uyarı: Konum şartı belirsiz")


def test_unknown_user_country_only_warns():
    out = lg.regate(EV, J("You must be based in the UK."), lg.build_context({}, {}))
    assert out["score"] == 72 and out["notes"][0].startswith("Uyarı: İngiltere'de yaşama şartı")


def test_timezone_decision():
    assert lg.regate(EV, J("Work within UTC-5 to -8."), TR_USER)["reason"] == "Saat dilimi şartı UTC-8..-5"
    assert lg.regate(EV, J("Work within UTC+1 to +3."), TR_USER)["score"] == 72


def test_sponsor_with_job_country():
    job = J("We cannot sponsor visas.", location="London, United Kingdom")
    assert lg.regate(EV, job, TR_USER)["reason"] == "İngiltere'de çalışma izni şartı, vize sponsorluğu yok"
    assert lg.regate(EV, J("We cannot sponsor visas."), TR_USER)["notes"][0] == "Uyarı: Vize sponsorluğu yok, ülke belirsiz"


def test_regate_idempotent_and_reversible():
    once = lg.regate(EV, J("US only."), TR_USER)
    assert lg.regate(once, J("US only."), TR_USER) == once
    back = lg.regate(once, J("Fully remote."), TR_USER)
    assert back == EV


def test_prefilter_and_unevaluated_untouched():
    pre = {"score": 0, "decision": "skip", "by": "prefilter", "reason": "Bölge kısıtı: x"}
    assert lg.regate(pre, J("US only."), TR_USER) is pre
    assert lg.regate({"form_location": []}, J("US only."), TR_USER) == {"form_location": []}


# --- Form sinyali -------------------------------------------------------------------------------

def test_form_signals():
    sig = lg.form_signals([{"label": "Are you currently living in the UK?"},
                           {"label": "Are you legally authorized to work in the United States?"},
                           {"label": "İngiltere'de ikamet ediyor musunuz?"},
                           {"label": "Kendinizi tanıtın"}])
    assert [(s["kind"], s["regions"]) for s in sig] == [("residence", ["GB"]), ("work_permit", ["US"])]


# --- Değerlendirme JSON'u, depo ve geri dönük uygulama ------------------------------------------

def _job(jid, desc, ai_eval=None, location="Remote"):
    return JobPosting(id=jid, source="test", external_id=jid, url=f"https://e.x/{jid}", title="Backend Developer",
                      company="Örnek AŞ", location=location, description=desc, ai_eval=ai_eval or {})


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(lg, "user_context", lambda: TR_USER)
    s = JobStore(str(tmp_path / "jobs.db"))
    run(s.init())
    return s


def test_eval_schema_has_location_requirement_no_extra_call(store, monkeypatch):
    from app.ai import evaluate as ev

    assert "location_requirement" in ev.EVAL_SCHEMA["properties"]
    assert "location_requirement" in ev.BATCH_SCHEMA["properties"]["results"]["items"]["properties"]
    calls = []

    async def fake_run_task(task, system, prompt, schema, **kw):
        calls.append(task)
        return {"profile_conflict": "none", "breakdown": [{"points": 20, "kind": "skill", "text": "Python"}],
                "location_requirement": {"regions": ["United Kingdom"], "residence": True,
                                         "work_permit": False, "timezone": None}}

    monkeypatch.setattr(ev, "run_task", fake_run_task)
    job = _job("a1", "Backend role. Python.")  # metinde şart yok; yapay zeka JSON'u söylüyor
    run(store.upsert([job]))
    res = run(ev.evaluate_job(job, store))
    assert calls == ["evaluate"]
    assert res["score"] == 15 and res["decision"] == "skip" and res["reason"] == "İngiltere'de yaşama şartı"
    assert res["location_requirement"]["regions"] == ["United Kingdom"]
    assert run(store.get("a1")).ai_eval["location_gate"]["raw_score"] == 70


def test_reevaluation_keeps_form_signals(store, monkeypatch):
    from app.ai import evaluate as ev

    async def fake_run_task(*a, **kw):
        return {"profile_conflict": "none", "breakdown": [{"points": 20, "kind": "skill", "text": "Python"}]}

    monkeypatch.setattr(ev, "run_task", fake_run_task)
    job = _job("a2", "Backend role.", {"form_location": lg.form_signals([{"label": "Are you currently living in the UK?"}])})
    run(store.upsert([job]))
    res = run(ev.evaluate_job(job, store))
    assert res["score"] == 15 and res["form_location"][0]["regions"] == ["GB"]


def test_record_form_signals_updates_evaluated_job(store):
    job = _job("f1", "Backend role. Python.", dict(EV))
    run(store.upsert([job]))
    assert run(lg.record_form_signals(job, [{"label": "Are you currently living in the UK?"}], store))
    got = run(store.get("f1")).ai_eval
    assert got["score"] == 15 and got["gate_reason"] == "İngiltere'de yaşama şartı"
    assert not run(lg.record_form_signals(run(store.get("f1")), [{"label": "Are you currently living in the UK?"}], store))


def test_regate_store_retroactive_and_sort(store):
    run(store.upsert([_job("r1", "You must be based in the UK.", dict(EV)),
                      _job("r2", "Python backend.", {**EV, "score": 60}),
                      _job("r3", "Must be located in a supported region.", {**EV, "score": 55}),
                      _job("r4", "US only.", {"score": 0, "decision": "skip", "by": "prefilter", "reason": "Bölge kısıtı"}),
                      _job("r5", "US only.")]))
    stats = run(lg.regate_store(store))
    assert stats == {"checked": 3, "changed": 2, "blocked": 1, "warn": 1}
    assert run(store.get("r1")).ai_eval["score"] == 15
    assert run(store.get("r3")).ai_eval["score"] == 55
    assert run(store.get("r4")).ai_eval["by"] == "prefilter"
    assert run(store.get("r5")).ai_eval == {}
    assert run(lg.regate_store(store))["changed"] == 0  # ikinci çalışma değiştirmez


def test_regate_script_dry_run(store):
    from scripts.regate_locations import _DryStore

    run(store.upsert([_job("s1", "US only.", dict(EV))]))
    assert run(lg.regate_store(_DryStore(store)))["changed"] == 1
    assert run(store.get("s1")).ai_eval["score"] == 72  # kuru çalışma yazmaz


# --- Uçtan uca: form sorusu kaydı ve Başvuran bilgileri alanları -------------------------------

def test_fill_answers_records_form_signal_and_applicant_fields(app_client):  # noqa: F811
    c = app_client
    a, _b = _two_users(c)
    h = _h(a["token"])
    fields = [f["key"] for f in c.get("/api/applicant", headers=h).json()["fields"]]
    assert "work_permit_countries" in fields and "relocation_countries" in fields
    r = c.put("/api/applicant", headers=h, json={"values": {"first_name": "Deniz", "country": "Türkiye"}})
    assert r.status_code == 200, r.text
    jid = c.post("/api/jobs/manual", headers=h, json={"text": "Backend Developer ilanı. Python. " * 5,
                                                       "title": "Backend Developer", "company": "Örnek"}).json()["id"]
    qs = [{"key": "f", "label": "Are you currently living in the UK?", "type": "file"}]
    r = c.post("/api/fill/answers", headers=h, json={"job_id": jid, "url": "https://x.example/j", "questions": qs})
    assert r.status_code == 200, r.text
    ev = c.get(f"/api/jobs/{jid}", headers=h).json()["ai_eval"]
    assert ev["form_location"][0]["regions"] == ["GB"] and "decision" not in ev


# --- "remote within X" ailesi (location-gate-2) ----------------------------------------------

BEYONDTRUST = ("Headquarters: Remote United Kingdom\n\nAbout the role. Fully remote within the UK, plus up to "
               "4 weeks per year under our Working Abroad policy. Join our engineering team.")


def test_beyondtrust_listing_blocks_turkey_user():
    job = J(BEYONDTRUST, location="Anywhere in the World")
    assert ("residence", ["GB"]) in [(r["kind"], r["regions"]) for r in lg.extract(job)]
    out = lg.regate({**EV, "score": 90}, job, TR_USER)
    assert out["score"] <= 15 and out["decision"] == "skip"
    assert "İngiltere'de yaşama şartı" in out["reason"]


@pytest.mark.parametrize("desc", [
    "Fully remote within the UK.", "This is a remote in the UK role.", "Remote - UK", "Remote (UK only)",
    "We are hiring UK-based remote engineers.", "UK remote position.", "Work anywhere in the UK.",
    "Candidates within the UK may apply.", "Remote: United Kingdom",
])
def test_remote_within_family_en(desc):
    assert ("residence", ["GB"]) in kinds(desc, location="Anywhere")


@pytest.mark.parametrize("desc", [
    "İngiltere içinden uzaktan çalışılır.", "İngiltere'de ikamet gerekir.",
])
def test_remote_within_family_tr(desc):
    assert ("residence", ["GB"]) in kinds(desc)


@pytest.mark.parametrize("desc", [
    "Work from anywhere in the world.", "Our UK customers love us.", "We work across time zones.",
    "Headquarters: United Kingdom", "Headquarters: Remote United Kingdom",
])
def test_remote_family_false_positives(desc):
    assert not [k for k in kinds(desc, location="Anywhere") if k[0] == "residence"]


def test_headquarters_alone_only_warns():
    out = lg.regate({**EV, "score": 90}, J("Headquarters: Remote United Kingdom", location="Anywhere"), TR_USER)
    assert out["score"] == 90 and out["decision"] == "apply"


def test_offices_uk_remote_europe_is_europe_requirement():
    k = kinds("We have offices in the UK and remote across Europe.")
    assert ("residence", ["EUROPE"]) in k and ("residence", ["GB"]) not in k
