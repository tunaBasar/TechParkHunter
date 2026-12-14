"""Faz B backend uçları: doldurma, kayıtlı cevaplar, gözlenen başvuru, Easy Apply, save-url.

Gerçek site, gerçek yapay zeka, gerçek veri dizini yok: tmp dizin, sahte httpx taşıyıcısı, sahte sağlayıcı.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app.platform import tenancy
from tests.test_tenancy import _h, _two_users, app_client, multiuser  # noqa: F401

JOB_TEXT = "Backend Developer ilanı. Python ve FastAPI ile servis geliştirme yapacaksınız. " * 3


@pytest.fixture(autouse=True)
def _restore_state():
    from app.platform import portability, scheduler
    from app.apply import fill as _fill

    _fill.reset_answers_guard()
    saved, jobs = dict(portability._sections), dict(scheduler._jobs)
    yield
    portability._sections.clear()
    portability._sections.update(saved)
    from app.apply import fill as _fill

    _fill.reset_answers_guard()
    scheduler._jobs.clear()
    scheduler._jobs.update(jobs)
    from app.ai.providers.registry import set_registry

    set_registry(None)


@pytest.fixture
def ab(app_client):
    c = app_client
    a, b = _two_users(c)
    return c, a, b, _h(a["token"]), _h(b["token"])


def _job(c, h, company="Örnek Yazılım", title="Backend Developer", text=JOB_TEXT):
    r = c.post("/api/jobs/manual", headers=h, json={"text": text, "title": title, "company": company})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _ready_packet(c, h, uid, job_id):
    pid = c.post(f"/api/jobs/{job_id}/packet", headers=h, json={}).json()["id"]
    time.sleep(0.3)
    from app.apply import packets as pk

    with tenancy.use_user(uid):
        pk._update(pid, status="ready", lang="tr", cover_letter="Merhaba, ekibinize katkı vermek isterim.",
                   answers=[{"key": "salary", "question": "Maaş beklentiniz", "answer": "Görüşmede konuşalım.",
                             "source": "profile"},
                            {"key": "why_company", "question": "Neden bu şirket?", "answer": "Backend işleri ilgimi çekiyor.",
                             "source": "life_doc"}])
    return pid


# --- fill/profile ----------------------------------------------------------------------------

def test_fill_profile(ab):
    c, a, b, ha, hb = ab
    assert c.get("/api/fill/profile").status_code == 401
    c.put("/api/applicant", headers=ha, json={"values": {"first_name": "Deniz", "last_name": "Örnek",
                                                           "email": "deniz@ornek.example"}})
    r = c.get("/api/fill/profile", headers=ha).json()
    assert r["first_name"] == "Deniz" and r["email"] == "deniz@ornek.example" and r["full_name"] == "Deniz Örnek"
    assert "password" not in json.dumps(r).lower()
    assert c.get("/api/fill/profile", headers=hb).json()["first_name"] == ""


# --- fill-context ----------------------------------------------------------------------------

def test_fill_context(ab):
    c, a, b, ha, hb = ab
    jid = _job(c, ha)
    r = c.get(f"/api/jobs/{jid}/fill-context", headers=ha)
    assert r.status_code == 200
    d = r.json()
    assert d["job"]["id"] == jid and d["job"]["company"] == "Örnek Yazılım" and d["job"]["source"] == "manual"
    assert set(d["job"]) == {"id", "title", "company", "url", "apply_url", "source"}
    assert d["saved_answers"] == [] and d["easy_apply"] == {"enabled": False, "remaining_today": 10, "min_interval_sec": 180}
    pid = _ready_packet(c, ha, a["user"]["id"], jid)
    d = c.get(f"/api/jobs/{jid}/fill-context", headers=ha).json()
    assert d["packet"]["id"] == pid and d["packet"]["status"] == "ready" and d["packet"]["lang"] == "tr"
    assert d["packet"]["answers"][0] == {"question": "Maaş beklentiniz", "answer": "Görüşmede konuşalım."}
    assert set(d["packet"]) == {"id", "status", "lang", "cover_letter", "answers", "cv_url"}
    assert c.get("/api/jobs/yok/fill-context", headers=ha).status_code == 404
    assert c.get(f"/api/jobs/{jid}/fill-context", headers=hb).status_code == 404  # B, A'nın ilanını görmez


# --- kayıtlı cevaplar ------------------------------------------------------------------------

def test_saved_answers_crud_and_isolation(ab):
    c, a, b, ha, hb = ab
    r = c.post("/api/fill/saved-answers", headers=ha, json={"items": [
        {"question": "Maaş Beklentiniz?", "value": "50.000 TL"},
        {"question": "Şifreniz", "value": "gizli"}, {"question": "TC Kimlik No", "value": "11111111110"}]})
    assert r.status_code == 200, r.text
    d = r.json()
    assert len(d["items"]) == 1 and {x["reason"] for x in d["rejected"]} == {"sensitive"}
    sid = d["items"][0]["id"]
    # aynı normalize anahtar upsert eder
    r = c.post("/api/fill/saved-answers", headers=ha, json={"items": [{"question": "maaş beklentiniz", "value": "60.000 TL"}]})
    assert r.json()["items"][0]["id"] == sid
    lst = c.get("/api/fill/saved-answers", headers=ha).json()
    assert lst == [{"id": sid, "question": "maaş beklentiniz", "value": "60.000 TL"}]
    # yalnız hassas soru: 422
    assert c.post("/api/fill/saved-answers", headers=ha, json={"items": [{"question": "Parola", "value": "x"}]}).status_code == 422
    assert c.post("/api/fill/saved-answers", headers=ha, json={"items": []}).status_code == 422
    # B görmez, değiştiremez, silemez
    assert c.get("/api/fill/saved-answers", headers=hb).json() == []
    assert c.patch(f"/api/fill/saved-answers/{sid}", headers=hb, json={"value": "x"}).status_code == 404
    assert c.delete(f"/api/fill/saved-answers/{sid}", headers=hb).status_code == 404
    assert c.patch(f"/api/fill/saved-answers/{sid}", headers=ha, json={"value": "70.000 TL"}).json()["value"] == "70.000 TL"
    assert c.delete(f"/api/fill/saved-answers/{sid}", headers=ha).json() == {"ok": True}
    assert c.delete(f"/api/fill/saved-answers/{sid}", headers=ha).status_code == 404
    assert c.patch(f"/api/fill/saved-answers/{sid}", headers=ha, json={"value": "x"}).status_code == 404


# --- fill/answers ----------------------------------------------------------------------------

def _q(key, label, type="text", options=None, required=False):
    d = {"key": key, "label": label, "type": type, "required": required}
    if options:
        d["options"] = options
    return d


def test_fill_answers_sources_and_rules(ab, monkeypatch):
    c, a, b, ha, hb = ab
    jid = _job(c, ha)
    _ready_packet(c, ha, a["user"]["id"], jid)
    c.post("/api/fill/saved-answers", headers=ha, json={"items": [
        {"question": "Linkedin profiliniz", "value": "linkedin.com/in/deniz-ornek"},
        {"question": "Çalışma şekli", "value": "Hibrit"}]})
    calls = []

    async def fake_run_task(task, system, prompt, schema=None, **kw):
        calls.append((task, prompt))
        assert task == "answers"
        return {"answers": [{"key": "0", "answer": "Python ile 3 yıl çalıştım."},
                            {"key": "1", "answer": "Kuzey Yazılım"},        # seçenekte yok -> null
                            {"key": "2", "answer": "Ankara"},               # seçenek
                            {"key": "3", "answer": None}]}                   # dayanaksız

    async def fake_final(text, kind, lang, context="", corpus_text=None):
        assert kind == "answers"
        return {"text": text}

    monkeypatch.setattr("app.ai.router.run_task", fake_run_task)
    monkeypatch.setattr("app.apply.fill._code_check", lambda t, lang, corpus: t)
    qs = [_q("li", "LinkedIn profiliniz"),
          _q("work", "Çalışma Şekli", "select", ["Ofis", "Hibrit", "Uzaktan"]),          # saved, seçenek eşleşir
          _q("sal", "Maaş beklentiniz nedir?", "textarea"),                              # packet (anahtar eşleme)
          _q("why", "Neden bu şirket?", "textarea"),                                     # packet (birebir soru)
          _q("cl", "Cover letter"),                                                      # packet ön yazı
          _q("free", "Deneyiminizi anlatın", "textarea"),                                # ai
          _q("lastco", "Son çalıştığınız şirket", "select", ["Alfa", "Beta"]),           # ai ama seçenekte yok
          _q("city", "Şehir", "select", ["ankara", "İzmir"]),                            # ai, seçenek
          _q("nothing", "Favori rengin"),                                                # ai null
          _q("pw", "Şifre", "password"), _q("tc", "TC Kimlik No"), _q("f", "CV yükle", "file")]
    r = c.post("/api/fill/answers", headers=ha, json={"job_id": jid, "url": "https://x.example/j", "questions": qs})
    assert r.status_code == 200, r.text
    got = {x["key"]: x for x in r.json()["answers"]}
    assert [x["key"] for x in r.json()["answers"]] == [q["key"] for q in qs]
    assert got["li"] == {"key": "li", "value": "linkedin.com/in/deniz-ornek", "source": "saved"}
    assert got["work"]["value"] == "Hibrit" and got["work"]["source"] == "saved"
    assert got["sal"] == {"key": "sal", "value": "Görüşmede konuşalım.", "source": "packet"}
    assert got["why"]["source"] == "packet" and got["cl"]["source"] == "packet"
    assert got["cl"]["value"].startswith("Merhaba")
    assert got["free"] == {"key": "free", "value": "Python ile 3 yıl çalıştım.", "source": "ai"}
    assert got["lastco"] == {"key": "lastco", "value": None, "source": "none"}
    assert got["city"] == {"key": "city", "value": "ankara", "source": "ai"}
    assert got["nothing"]["value"] is None
    for k in ("pw", "tc", "f"):
        assert got[k] == {"key": k, "value": None, "source": "none"}
    assert len(calls) == 1 and "Şifre" not in calls[0][1] and "TC Kimlik" not in calls[0][1]  # tek çağrı, hassas soru gitmez


def test_fill_answers_no_provider_and_ungrounded(ab, monkeypatch):
    c, a, b, ha, hb = ab
    # sağlayıcı atanmamış: hata değil, null
    r = c.post("/api/fill/answers", headers=ha, json={"url": "https://x.example/j", "questions": [_q("a", "Kendinizi tanıtın")]})
    assert r.status_code == 200 and r.json()["answers"] == [{"key": "a", "value": None, "source": "none"}]

    async def fake_run_task(*a, **k):
        return {"answers": [{"key": "0", "answer": "Uydurma cümle."}]}

    async def empty_final(text, kind, lang, context="", corpus_text=None):
        return {"text": ""}  # doğrulayıcı hepsini çıkardı

    monkeypatch.setattr("app.ai.router.run_task", fake_run_task)
    monkeypatch.setattr("app.apply.fill._code_check", lambda t, lang, corpus: "")
    r = c.post("/api/fill/answers", headers=ha, json={"url": "", "questions": [_q("a", "Kendinizi tanıtın")]})
    assert r.json()["answers"][0] == {"key": "a", "value": None, "source": "none"}

    async def boom(*a, **k):
        raise RuntimeError("sağlayıcı çöktü")

    monkeypatch.setattr("app.ai.router.run_task", boom)
    assert c.post("/api/fill/answers", headers=ha, json={"url": "", "questions": [_q("a", "x")]}).status_code == 200
    # sınırlar
    assert c.post("/api/fill/answers", headers=ha, json={"url": "", "questions": [_q(f"k{i}", "s") for i in range(31)]}).status_code == 422
    assert c.post("/api/fill/answers", headers=ha, json={"url": "", "questions": [_q(f"k{i}", "s") for i in range(30)]}).status_code == 200


def test_fill_answers_isolation(ab):
    c, a, b, ha, hb = ab
    c.post("/api/fill/saved-answers", headers=ha, json={"items": [{"question": "Ehliyet var mı", "value": "ZZGIZLI"}]})
    r = c.post("/api/fill/answers", headers=hb, json={"url": "", "questions": [_q("e", "Ehliyet var mı")]})
    assert r.json()["answers"][0]["value"] is None and "ZZGIZLI" not in r.text


# --- observed ----------------------------------------------------------------------------------

def test_observed_happy_duplicate_and_isolation(ab):
    c, a, b, ha, hb = ab
    jid = _job(c, ha)
    body = {"job_id": jid, "url": "https://boards.greenhouse.io/x/jobs/1", "company": "Örnek Yazılım",
            "title": "Backend Developer", "ats": "greenhouse", "evidence": "submit_click", "via": "in_app"}
    r = c.post("/api/applications/observed", headers=ha, json=body)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["ok"] is True and d["duplicate"] is False and isinstance(d["application_id"], int)
    assert c.get(f"/api/jobs/{jid}", headers=ha).json()["status"] == "applied"
    assert c.get(f"/api/jobs/{jid}/packet", headers=ha).json()["status"] == "applied"
    apps = c.get("/api/applications", headers=ha).json()
    assert len(apps) == 1 and apps[0]["id"] == d["application_id"]
    assert apps[0]["channel"] == "in_app" and "greenhouse" in apps[0]["notes"] and "submit_click" in apps[0]["notes"]
    # tekrar: yeni kayıt yok
    r2 = c.post("/api/applications/observed", headers=ha, json=body).json()
    assert r2 == {"ok": True, "application_id": d["application_id"], "duplicate": True}
    assert len(c.get("/api/applications", headers=ha).json()) == 1
    # B'nin kaydı yok; kendi ilanı olmadan URL ile gelirse iş açılır
    assert c.get("/api/applications", headers=hb).json() == []
    r3 = c.post("/api/applications/observed", headers=hb, json={
        "url": "https://jobs.lever.co/acme/123", "company": "Acme", "title": "SRE", "evidence": "success_text",
        "via": "in_app"})
    assert r3.status_code == 200 and r3.json()["duplicate"] is False
    assert c.post("/api/applications/observed", headers=hb, json={
        "url": "https://jobs.lever.co/acme/123", "evidence": "url_change", "via": "in_app"}).json()["duplicate"] is True
    assert len(c.get("/api/applications", headers=ha).json()) == 1
    # doğrulama hataları
    assert c.post("/api/applications/observed", headers=ha, json={"evidence": "submit_click", "via": "in_app"}).status_code == 422
    assert c.post("/api/applications/observed", headers=ha, json={"url": "https://x.example", "evidence": "hayal", "via": "in_app"}).status_code == 422
    assert c.post("/api/applications/observed", headers=ha, json={"url": "https://x.example", "evidence": "submit_click", "via": "manual"}).status_code == 422


# --- Easy Apply --------------------------------------------------------------------------------

def _enable(c, h, **kw):
    r = c.put("/api/settings", headers=h, json={"easy_apply_enabled": True, **kw})
    assert r.status_code == 200, r.text
    return r.json()


def _age_approvals(uid, seconds=0, day_shift=0):
    """Önceki onayları geriye çeker (aralık/gün testleri için)."""
    from app.platform.db import connect

    with tenancy.use_user(uid), connect() as con:
        for r in con.execute("SELECT id, created_at, day FROM easy_apply_approvals").fetchall():
            t = datetime.fromisoformat(r["created_at"]) - timedelta(seconds=seconds)
            con.execute("UPDATE easy_apply_approvals SET created_at=? WHERE id=?", (t.isoformat(), r["id"]))


H1, H2 = "a" * 16, "b" * 16


def test_easy_apply_settings_defaults_and_clamps(ab):
    c, a, b, ha, hb = ab
    s = c.get("/api/settings", headers=ha).json()
    assert s["easy_apply_enabled"] is False and s["easy_apply_daily_limit"] == 10 and s["easy_apply_min_interval_sec"] == 180
    s = c.put("/api/settings", headers=ha, json={"easy_apply_daily_limit": 999, "easy_apply_min_interval_sec": 5}).json()
    assert s["easy_apply_daily_limit"] == 25 and s["easy_apply_min_interval_sec"] == 60
    assert c.put("/api/settings", headers=ha, json={"easy_apply_enabled": "evet"}).json()["easy_apply_enabled"] is False
    assert c.get("/api/settings", headers=hb).json()["easy_apply_daily_limit"] == 10


def test_easy_apply_disabled_403(ab):
    c, a, b, ha, hb = ab
    r = c.post("/api/easy-apply/approvals", headers=ha, json={"url": "https://www.linkedin.com/jobs/view/1", "snapshot_hash": H1})
    assert r.status_code == 403 and "detail" in r.json()


def test_easy_apply_flow_limits_single_use(ab):
    c, a, b, ha, hb = ab
    uid = a["user"]["id"]
    _enable(c, ha, easy_apply_daily_limit=2)
    j1 = _job(c, ha, "Birinci AŞ", "Dev 1")
    j2 = _job(c, ha, "İkinci AŞ", "Dev 2", text=JOB_TEXT + " ikinci")
    j3 = _job(c, ha, "Üçüncü AŞ", "Dev 3", text=JOB_TEXT + " üçüncü")
    r = c.post("/api/easy-apply/approvals", headers=ha, json={"job_id": j1, "url": "https://www.linkedin.com/jobs/view/1", "snapshot_hash": H1})
    assert r.status_code == 200, r.text
    ap = r.json()
    exp = datetime.fromisoformat(ap["expires_at"])
    assert 110 < (exp - datetime.now(timezone.utc)).total_seconds() <= 120
    assert c.get(f"/api/jobs/{j1}/fill-context", headers=ha).json()["easy_apply"] == {
        "enabled": True, "remaining_today": 1, "min_interval_sec": 180}  # sayaç onayda düştü
    # aralık: hemen ikincisi 429 + retry_after
    r = c.post("/api/easy-apply/approvals", headers=ha, json={"job_id": j2, "url": "https://www.linkedin.com/jobs/view/2", "snapshot_hash": H2})
    assert r.status_code == 429 and 0 < r.json()["retry_after"] <= 180 and "detail" in r.json()
    assert r.headers["retry-after"] == str(r.json()["retry_after"])
    # hash farklı: 409, onay yanmaz
    url = f"/api/easy-apply/approvals/{ap['approval_id']}/result"
    assert c.post(url, headers=ha, json={"snapshot_hash": H2, "ok": True}).status_code == 409
    assert c.post(f"/api/easy-apply/approvals/yok/result", headers=ha, json={"snapshot_hash": H1, "ok": True}).status_code == 404
    # B, A'nın onayını kullanamaz
    assert c.post(url, headers=hb, json={"snapshot_hash": H1, "ok": True}).status_code == 404
    # başarılı sonuç: başvuru kaydı (easy_apply kanalı)
    r = c.post(url, headers=ha, json={"snapshot_hash": H1, "ok": True})
    assert r.status_code == 200 and r.json()["ok"] is True and r.json()["duplicate"] is False
    apps = c.get("/api/applications", headers=ha).json()
    assert len(apps) == 1 and apps[0]["channel"] == "easy_apply" and apps[0]["company"] == "Birinci AŞ"
    # tek kullanımlık
    assert c.post(url, headers=ha, json={"snapshot_hash": H1, "ok": True}).status_code == 409
    assert len(c.get("/api/applications", headers=ha).json()) == 1
    # aralık geçince ikinci onay; sonra günlük sınır 429
    _age_approvals(uid, seconds=200)
    assert c.post("/api/easy-apply/approvals", headers=ha, json={"job_id": j2, "url": "https://www.linkedin.com/jobs/view/2", "snapshot_hash": H2}).status_code == 200
    _age_approvals(uid, seconds=400)
    r = c.post("/api/easy-apply/approvals", headers=ha, json={"job_id": j3, "url": "https://www.linkedin.com/jobs/view/3", "snapshot_hash": H1})
    assert r.status_code == 429 and r.json()["retry_after"] >= 1
    assert c.get(f"/api/jobs/{j3}/fill-context", headers=ha).json()["easy_apply"]["remaining_today"] == 0
    # B'nin sayacı etkilenmedi ve mod kapalı
    assert c.post("/api/easy-apply/approvals", headers=hb, json={"url": "https://www.linkedin.com/jobs/view/9", "snapshot_hash": H1}).status_code == 403


def test_easy_apply_not_ok_result_and_409_rules(ab):
    c, a, b, ha, hb = ab
    uid = a["user"]["id"]
    _enable(c, ha, easy_apply_min_interval_sec=60)
    j1 = _job(c, ha, "Aynı Firma A.Ş.", "Dev 1")
    ap = c.post("/api/easy-apply/approvals", headers=ha, json={"job_id": j1, "snapshot_hash": H1}).json()
    r = c.post(f"/api/easy-apply/approvals/{ap['approval_id']}/result", headers=ha,
               json={"snapshot_hash": H1, "ok": False, "reason": "sayfa değişti"})
    assert r.status_code == 200 and r.json()["ok"] is False and c.get("/api/applications", headers=ha).json() == []
    _age_approvals(uid, seconds=100)
    # bu ilana başvuruldu: 409
    c.post("/api/applications/observed", headers=ha, json={"job_id": j1, "url": "https://x.example", "evidence": "submit_click", "via": "in_app"})
    r = c.post("/api/easy-apply/approvals", headers=ha, json={"job_id": j1, "snapshot_hash": H2})
    assert r.status_code == 409
    # aynı firmaya önceki başvuru: başka ilan, aynı firma (hukuki ek farklı) 409
    j2 = _job(c, ha, "Aynı Firma Anonim Şirketi", "Dev 2", text=JOB_TEXT + " iki")
    r = c.post("/api/easy-apply/approvals", headers=ha, json={"job_id": j2, "snapshot_hash": H2})
    assert r.status_code == 409 and "daha önce" in r.json()["detail"]
    # firma bilgisi gövdeden de gelir
    r = c.post("/api/easy-apply/approvals", headers=ha, json={"url": "https://www.linkedin.com/jobs/view/7", "company": "Aynı Firma", "snapshot_hash": H2})
    assert r.status_code == 409
    assert c.post("/api/easy-apply/approvals", headers=ha, json={"url": "https://www.linkedin.com/jobs/view/7", "company": "Başka", "snapshot_hash": H2}).status_code == 200
    # kısa hash 422
    assert c.post("/api/easy-apply/approvals", headers=ha, json={"snapshot_hash": "x"}).status_code == 422


def test_easy_apply_approval_unit_limits(multiuser):
    """Süre ve kısıtlar kod düzeyinde: ayar alt sınırın altına çekilemez, onay süresi 120 sn."""
    from app.apply import easy_apply as ea

    assert ea.APPROVAL_TTL_SEC == 120 and ea.clamp_daily(100) == 25 and ea.clamp_interval(1) == 60
    assert ea.clamp_daily("x") == 10 and ea.clamp_interval(None) == 180


# --- save-url ----------------------------------------------------------------------------------

JSONLD_PAGE = """<html><head><title>Sayfa</title><script type="application/ld+json">
{"@context":"https://schema.org","@type":"JobPosting","title":"Senior Python Engineer",
 "description":"<p>Python ve FastAPI ile servisler geliştireceksiniz. PostgreSQL deneyimi aranır.</p>",
 "datePosted":"2026-12-01","hiringOrganization":{"@type":"Organization","name":"Acme Teknoloji"},
 "jobLocation":{"@type":"Place","address":{"addressLocality":"Ankara","addressCountry":"TR"}}}
</script></head><body>x</body></html>"""


@pytest.fixture
def fake_web(monkeypatch):
    from app.jobs import save_url as su

    seen = []
    state = {"handler": lambda req: httpx.Response(200, text=JSONLD_PAGE, headers={"content-type": "text/html"})}

    def make():
        def handler(req):
            seen.append(str(req.url))
            return state["handler"](req)
        return httpx.AsyncClient(transport=httpx.MockTransport(handler))

    monkeypatch.setattr(su, "make_client", make)
    monkeypatch.setattr(su, "host_is_private", lambda host: host in ("localhost", "127.0.0.1", "10.0.0.5"))
    return seen, state


def test_save_url_jsonld_and_dedupe(ab, fake_web):
    c, a, b, ha, hb = ab
    seen, _ = fake_web
    r = c.post("/api/jobs/save-url", headers=ha, json={"url": "https://careers.acme.example/jobs/42/?utm_source=x"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["created"] is True and d["job_id"].startswith("shared_")
    assert len(seen) == 1  # tek istek
    job = c.get(f"/api/jobs/{d['job_id']}", headers=ha).json()
    assert job["title"] == "Senior Python Engineer" and job["company"] == "Acme Teknoloji"
    assert job["source"] == "shared" and "FastAPI" in job["description"] and job["location"] == "Ankara, TR"
    r2 = c.post("/api/jobs/save-url", headers=ha, json={"url": "https://careers.acme.example/jobs/42/?utm_source=x"}).json()
    assert r2 == {"job_id": d["job_id"], "created": False} and len(seen) == 1  # tekrar: çekilmez
    # B'nin listesinde yok; B kaydedince kendi DB'sine yazılır
    assert c.get(f"/api/jobs/{d['job_id']}", headers=hb).status_code == 404
    assert c.post("/api/jobs/save-url", headers=hb, json={"url": "https://careers.acme.example/jobs/42"}).json()["created"] is True


def test_save_url_shared_title_overrides_and_no_ldjson(ab, fake_web):
    c, a, b, ha, hb = ab
    seen, state = fake_web
    state["handler"] = lambda req: httpx.Response(200, text="<html><head><title>Kariyer Sayfası</title></head><body><main>" + "Backend geliştirici arıyoruz. Python bilgisi şart. " * 5 + "</main></body></html>")
    d = c.post("/api/jobs/save-url", headers=ha, json={"url": "https://jobs.firma.example/ilan/1", "title": "Benim Başlık"}).json()
    job = c.get(f"/api/jobs/{d['job_id']}", headers=ha).json()
    assert job["title"] == "Kariyer Sayfası" and "Python" in job["description"]


@pytest.mark.parametrize("url", ["https://www.linkedin.com/jobs/view/123456/", "https://tr.indeed.com/viewjob?jk=abc",
                                 "https://www.kariyer.net/is-ilani/x-123", "https://www.secretcv.com/ilan/1"])
def test_save_url_login_sites_not_fetched(ab, fake_web, url):
    c, a, b, ha, hb = ab
    seen, _ = fake_web
    r = c.post("/api/jobs/save-url", headers=ha, json={"url": url, "title": "Yazılım Mühendisi", "text": "Paylaşılan ilan metni " * 10})
    assert r.status_code == 200 and r.json()["created"] is True
    assert seen == []  # ağa çıkılmadı
    job = c.get(f"/api/jobs/{r.json()['job_id']}", headers=ha).json()
    assert job["title"] == "Yazılım Mühendisi" and "Paylaşılan ilan metni" in job["description"] and job["source"] == "shared"


def test_save_url_size_limit_and_errors(ab, fake_web):
    c, a, b, ha, hb = ab
    seen, state = fake_web
    big = "<html><body>" + "x" * (2 * 1024 * 1024 + 10) + "</body></html>"
    state["handler"] = lambda req: httpx.Response(200, text=big)
    # sınır aşıldı + paylaşılan başlık yok: 422
    r = c.post("/api/jobs/save-url", headers=ha, json={"url": "https://jobs.example.org/big"})
    assert r.status_code == 422
    # başlıkla: sayfa yok sayılır, kayıt paylaşılan başlıkla açılır
    r = c.post("/api/jobs/save-url", headers=ha, json={"url": "https://jobs.example.org/big", "title": "Büyük sayfa ilanı"})
    assert r.status_code == 200 and r.json()["created"] is True
    # sunucu hatası
    state["handler"] = lambda req: httpx.Response(500)
    assert c.post("/api/jobs/save-url", headers=ha, json={"url": "https://jobs.example.org/err"}).status_code == 422
    # geçersiz şema, özel adres
    assert c.post("/api/jobs/save-url", headers=ha, json={"url": "javascript:alert(1)"}).status_code == 422
    assert c.post("/api/jobs/save-url", headers=ha, json={"url": "ftp://x.example/a"}).status_code == 422
    n = len(seen)
    assert c.post("/api/jobs/save-url", headers=ha, json={"url": "http://127.0.0.1:8000/admin"}).status_code == 422
    assert c.post("/api/jobs/save-url", headers=ha, json={"url": "http://localhost/x", "title": "yerel"}).status_code == 200
    assert len(seen) == n  # özel adrese istek atılmadı
    # yönlendirme özel adrese: reddedilir
    state["handler"] = lambda req: httpx.Response(302, headers={"location": "http://10.0.0.5/secret"})
    assert c.post("/api/jobs/save-url", headers=ha, json={"url": "https://jobs.example.org/redir"}).status_code == 422
    assert not any("10.0.0.5" in s for s in seen)
    assert c.post("/api/jobs/save-url", headers=ha, json={}).status_code == 422


def test_settings_remaining_today_read_only(ab):
    c, a, b, ha, hb = ab
    s = c.get("/api/settings", headers=ha).json()
    assert s["easy_apply_remaining_today"] == 10
    s = c.put("/api/settings", headers=ha, json={"easy_apply_enabled": True, "easy_apply_daily_limit": 3,
                                                  "easy_apply_remaining_today": 99}).json()
    assert s["easy_apply_remaining_today"] == 3  # PUT'ta yok sayılır
    c.post("/api/easy-apply/approvals", headers=ha, json={"url": "https://www.linkedin.com/jobs/view/5", "snapshot_hash": H1})
    assert c.get("/api/settings", headers=ha).json()["easy_apply_remaining_today"] == 2
    assert c.get("/api/settings", headers=hb).json()["easy_apply_remaining_today"] == 10


# --- share-title: sayfa başlığı istemci başlığından önce gelir ---
import asyncio as _aio

from app.jobs.save_url import build_shared_job as _bsj

_GH = "https://job-boards.greenhouse.io/gitlab/jobs/8771512002"


def _run(url, title="", html=None, text=""):
    async def f(u):
        if html is None:
            raise RuntimeError("down")
        return html
    return _aio.run(_bsj(url, title=title, text=text, fetch=f))


def test_share_greenhouse_title_company():
    h = "<html><head><title>Job Application for Backend Engineer, GitLab Orbit at GitLab</title></head><body>x</body></html>"
    j = _run(_GH, "Bu ilana bak", h)
    assert j.title == "Backend Engineer, GitLab Orbit" and j.company == "GitLab"


def test_share_page_title_beats_client():
    h = "<html><head><title>Some Page Role</title></head><body>x</body></html>"
    assert _run("https://example.com/j/1", "Bu ilana bak", h).title == "Some Page Role"


def test_share_client_title_when_fetch_fails():
    assert _run("https://example.com/j/1", "Bu ilana bak", None).title == "Bu ilana bak"


def test_share_client_title_when_page_has_no_title():
    assert _run("https://example.com/j/1", "Benim başlık", "<html><body>x</body></html>").title == "Benim başlık"


def test_share_blocked_site_client_title():
    assert _run("https://www.linkedin.com/jobs/view/1", "Dev Role", "<title>Z</title>").title == "Dev Role"


def test_share_jsonld_priority():
    h = ('<html><head><title>Job Application for Wrong at Other</title>'
         '<script type="application/ld+json">{"@type":"JobPosting","title":"Real Title",'
         '"hiringOrganization":{"name":"RealCo"},"description":"d"}</script></head><body>x</body></html>')
    j = _run(_GH, "Bu ilana bak", h)
    assert j.title == "Real Title" and j.company == "RealCo"


def test_parse_ats_title_dash_in_title():
    from app.jobs.save_url import parse_ats_title
    t, c = parse_ats_title(
        "Spotify - 2027 Summer Internship, Research Scientist - PhD, Content Platform (London)",
        "https://jobs.lever.co/spotify/1")
    assert t == "2027 Summer Internship, Research Scientist - PhD, Content Platform (London)" and c == "Spotify"
    t, c = parse_ats_title("Backend Engineer - Platform - Acme", "https://apply.workable.com/acme/j/1")
    assert t == "Backend Engineer - Platform" and c == "Acme"


def test_fill_answers_single_call_cache_coalesce_limit(ab, monkeypatch):
    """Bir /fill/answers = en çok 1 sağlayıcı çağrısı (validate/yeniden yazım yok); aynı soru kümesi
    önbellekten; eşzamanlı aynı istek paylaşılır; iş başına 10 dk'da 3 çağrı, sonra 429 ve çağrı yok."""
    import asyncio

    from app.apply import fill

    c, a, b, ha, hb = ab
    jid = _job(c, ha)
    calls = []

    async def fake_run_task(task, system, prompt, schema=None, **kw):
        calls.append(task)
        await asyncio.sleep(0.05)
        return {"answers": [{"key": "0", "answer": "Python ile servis geliştirdim."}]}

    monkeypatch.setattr("app.ai.router.run_task", fake_run_task)
    body = {"job_id": jid, "url": "", "questions": [_q("a", "Deneyiminizi anlatın", "textarea")]}
    r = c.post("/api/fill/answers", headers=ha, json=body)
    assert r.status_code == 200 and calls == ["answers"]           # tek çağrı, validate yok
    for _ in range(5):                                             # döngü: aynı sorular yeniden -> önbellek
        assert c.post("/api/fill/answers", headers=ha, json=body).json() == r.json()
    assert len(calls) == 1
    # başka kullanıcı önbelleği paylaşmaz
    c.post("/api/fill/answers", headers=hb, json=body)
    assert len(calls) == 2

    # eşzamanlı aynı istek birleşir
    fill.reset_answers_guard()
    calls.clear()

    async def both():
        with tenancy.use_user(a["user"]["id"]):
            qs = [_q("z", "Neden biz?", "textarea")]
            return await asyncio.gather(*[fill.answer_questions(jid, "", None, qs) for _ in range(4)])

    res = asyncio.run(both())
    assert len(calls) == 1 and all(x == res[0] for x in res)

    # sınır: farklı soru kümeleriyle 3 çağrı, 4. 429 ve çağrı yok
    fill.reset_answers_guard()
    calls.clear()
    for i in range(3):
        assert c.post("/api/fill/answers", headers=ha, json={**body, "questions": [_q("a", f"Soru {i} nedir")]}).status_code == 200
    r = c.post("/api/fill/answers", headers=ha, json={**body, "questions": [_q("a", "Dördüncü soru nedir")]})
    assert r.status_code == 429 and "sınır" in r.json()["detail"] and r.json()["retry_after"] > 0
    assert len(calls) == 3
    # sorusu kayıtlı/paketten gelen istek sınırdan etkilenmez
    c.post("/api/fill/saved-answers", headers=ha, json={"items": [{"question": "Ehliyet var mı", "value": "Evet"}]})
    assert c.post("/api/fill/answers", headers=ha, json={**body, "questions": [_q("e", "Ehliyet var mı")]}).status_code == 200


def test_fill_answers_eeo_never_ai(ab, monkeypatch):
    """Gönüllü kimlik (EEO) soruları yapay zekaya gitmez; kayıtlı cevap varsa o, yoksa boş."""
    from app.apply.safety import is_eeo

    c, a, b, ha, hb = ab
    calls = []

    async def fake_run_task(task, system, prompt, schema=None, **kw):
        calls.append(prompt)
        return {"answers": [{"key": "0", "answer": "Male"}]}

    monkeypatch.setattr("app.ai.router.run_task", fake_run_task)
    c.post("/api/fill/saved-answers", headers=ha, json={"items": [{"question": "Veteran Status", "value": "I am not a protected veteran"}]})
    qs = [_q("g", "Gender", "select", ["Male", "Female", "Decline To Self Identify"]),
          _q("r", "Are you Hispanic/Latino?", "select", ["Yes", "No"]),
          _q("v", "Veteran Status", "select", ["I am not a protected veteran", "I identify as one or more"]),
          _q("d", "Disability Status", "select", ["Yes", "No"]),
          _q("c", "Cinsiyetiniz"), _q("p", "Pronouns")]
    r = c.post("/api/fill/answers", headers=ha, json={"url": "https://x.example/j", "questions": qs})
    got = {x["key"]: x for x in r.json()["answers"]}
    assert calls == []
    assert got["v"]["value"] == "I am not a protected veteran" and got["v"]["source"] == "saved"
    for k in ("g", "r", "d", "c", "p"):
        assert got[k]["value"] is None
    for t in ("Race", "Ethnicity", "Sexual orientation", "Engellilik durumu", "Voluntary Self-Identification"):
        assert is_eeo(t), t
    for t in ("Gazi Üniversitesi", "Why do you want to join?", "Years of experience", "Embrace change?"):
        assert not is_eeo(t), t
