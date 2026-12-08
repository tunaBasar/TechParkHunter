"""apply hattı: güvenli tıklama/yazma, form doldurucu (yerel fixture formlar),
paketler, mükerrer başvuru engeli, retention, canlı görünüm.

Gerçek site, gerçek sağlayıcı, gerçek veri dizini ya da gerçek tarayıcı profili
kullanılmaz. Fixture'lardaki kişi sahtedir (Deniz Örnek).
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import sqlite3
import time
from pathlib import Path

import pytest

from app.apply.safety import check_click, classify_button, is_sensitive

ROOT = Path(__file__).resolve().parents[1]
FIX = Path(__file__).parent / "fixtures" / "apply"

APPLICANT = {"first_name": "Deniz", "middle_name": "", "last_name": "Örnek",
             "email": "deniz@ornek.example", "phone": "+90 555 000 00 00", "city": "Örnekşehir",
             "country": "Türkiye", "linkedin": "linkedin.com/in/deniz-ornek",
             "github": "github.com/deniz-ornek", "portfolio": "", "postal_code": "00000"}
PACKET = {"id": "pk1", "cover_letter": "Merhaba, Deniz Örnek. Python ile Hal Takip uygulamasını geliştirdim.",
          "answers": [{"key": "why_company", "answer": "Ekibinizin backend işleri ilgimi çekiyor."},
                      {"key": "salary", "answer": "Görüşmede konuşabiliriz."}]}

LIFE_DOC = """# Deniz Örnek

## Deneyim
- Kuzey Yazılım, Stajyer Backend Geliştirici, 2022-2023.
- Python ve Django ile Hal Takip adlı stok uygulamasını geliştirdim.
- PostgreSQL sorgularını iyileştirerek rapor süresini %30 kısalttım.

## Eğitim
- Örnekşehir Üniversitesi, Bilgisayar Mühendisliği, 2024 mezun.
"""


# --- Saf kurallar ----------------------------------------------------------------

@pytest.mark.parametrize("text,kind", [
    ("Submit application", "submit"), ("Submit", "submit"), ("Apply", "submit"), ("Apply now", "submit"),
    ("Send", "submit"), ("Complete", "submit"), ("Başvur", "submit"), ("BAŞVUR", "submit"),
    ("Başvuruyu gönder", "submit"), ("Gönder", "submit"), ("Tamamla", "submit"),
    ("Continue to apply", "submit"), ("Next", "next"), ("Continue", "next"), ("Review", "next"),
    ("Review your application", "next"), ("İleri", "next"), ("Devam", "next"), ("Devam et", "next"),
    ("İncele", "next"), ("Kaydet ve ilerle", "other"), ("Back", "other"), ("", "other"),
])
def test_classify_button(text, kind):
    assert classify_button(text) == kind


def test_check_click_rules():
    assert check_click({"text": "Submit application"}, "next")
    assert check_click({"text": "Next"}, "next") is None
    assert check_click({"text": "Kaydet"}, "next")
    assert check_click({"text": "Easy Apply"}, "open") is None
    assert check_click({"text": "Easy Apply"}, "open", form_present=True)
    assert check_click({"text": "Submit"}, "open")
    assert check_click({"text": "Easy Apply", "submitter": True}, "open")
    assert check_click({"type": "checkbox", "label": "Send me the newsletter"}, "check")
    assert check_click({"type": "checkbox", "label": "Ticari elektronik ileti"}, "check")
    assert check_click({"text": "x"}, "whatever")


@pytest.mark.parametrize("meta,sensitive", [
    ({"type": "password"}, True), ({"name": "tckn"}, True), ({"label": "TC Kimlik No"}, True),
    ({"label": "T.C. Kimlik Numarası"}, True), ({"name": "sifre"}, True), ({"label": "Parola"}, True),
    ({"label": "National ID"}, True), ({"label": "Identity number"}, True),
    ({"autocomplete": "new-password"}, True), ({"id": "tc_no"}, True),
    ({"label": "First name"}, False), ({"label": "E-posta"}, False), ({"name": "contact"}, False),
    ({"label": "Etc"}, False), ({"name": "postal_code"}, False),
])
def test_is_sensitive(meta, sensitive):
    assert is_sensitive(meta) is sensitive


def test_only_safe_helpers_touch_the_page():
    """app/apply ve app/live içinde safe_click dışında tıklama/Enter/form gönderimi yok."""
    banned = [re.compile(r"\.click\("), re.compile(r"\.press\(\s*['\"]Enter"),
              re.compile(r"form\.submit|\.submit\(\)|requestSubmit|\.dispatch_event\(|\.tap\(|\.check\(")]
    offenders = []
    for d in ("app/apply", "app/live"):
        for f in (ROOT / d).rglob("*.py"):
            if f.name == "safety.py":
                continue
            for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
                if any(rx.search(line) for rx in banned):
                    offenders.append(f"{f.relative_to(ROOT)}:{i}: {line.strip()}")
    assert not offenders, offenders
    src = (ROOT / "app/apply/safety.py").read_text(encoding="utf-8")
    # safety.py içinde tek bir tıklama noktası var, o da safe_click içinde.
    code = src.split('"""', 2)[2]  # modül belgesini atla
    assert len(re.findall(r"\.click\(", code)) == 1
    body = src.split("async def safe_click", 1)[1].split("\nasync def ", 1)[0]
    assert ".click(" in body
    assert not re.search(r"\.press\(", code)


# --- Form doldurucu: yerel fixture formlar ----------------------------------------------

async def _run_fill(name: str, tmp_path: Path, packet=None):
    from playwright.async_api import async_playwright

    from app.apply.filler import fill_form

    cv = tmp_path / "cv.pdf"
    cv.write_bytes(b"%PDF-1.4 sahte")
    cover = tmp_path / "cover.txt"
    cover.write_text("sahte", encoding="utf-8")
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        try:
            page = await browser.new_page(viewport={"width": 1280, "height": 900})
            await page.goto((FIX / name).as_uri())
            report = await fill_form(page, APPLICANT, packet or PACKET, {"cv": cv, "cover": cover}, pause=0.1)
            await asyncio.sleep(0.3)
            state = await page.evaluate("""() => {
              const v = {};
              document.querySelectorAll('input,textarea,select').forEach(e => {
                v[e.id] = e.type === 'file' ? e.files.length : (e.type === 'checkbox' ? e.checked : e.value); });
              return {v, submitted: window.__submitted || 0, submitClicks: window.__submitClicks || 0,
                      clicks: window.__clicks || 0};
            }""")
            return report, state
        finally:
            await browser.close()


def test_fill_linkedin_like_multistep_modal(tmp_path):
    report, st = asyncio.run(_run_fill("multistep_modal.html", tmp_path))
    v = st["v"]
    assert report["state"] == "ready", report
    assert st["submitted"] == 0 and st["submitClicks"] == 0
    assert v["fn"] == "Deniz" and v["ln"] == "Örnek" and v["em"] == "deniz@ornek.example"
    assert v["ph"].startswith("+90")
    assert v["pw"] == "" and v["tc"] == "" and v["nid"] == ""
    assert v["cv"] == 1
    assert v["cl"].startswith("Merhaba") and v["why"].startswith("Ekibinizin")
    assert v["sal"] == "Görüşmede konuşabiliriz."
    assert v["news"] is False
    assert len(report["skipped_sensitive"]) == 3


def test_fill_greenhouse_like_single_page(tmp_path):
    report, st = asyncio.run(_run_fill("single_page.html", tmp_path))
    v = st["v"]
    assert report["state"] == "ready", report
    assert st["submitted"] == 0 and st["submitClicks"] == 0
    assert v["first_name"] == "Deniz" and v["last_name"] == "Örnek"
    assert v["resume"] == 1 and v["li"] == "linkedin.com/in/deniz-ornek" and v["gh"] == "github.com/deniz-ornek"
    assert v["cover"].startswith("Merhaba")
    assert v["sifre"] == "" and v["ident"] == ""
    assert v["loc"] == "Örnekşehir"


def test_fill_turkish_steps(tmp_path):
    report, st = asyncio.run(_run_fill("turkish_steps.html", tmp_path))
    v = st["v"]
    assert report["state"] == "ready", report
    assert st["submitted"] == 0 and st["submitClicks"] == 0
    assert v["ad"] == "Deniz" and v["soyad"] == "Örnek" and v["ep"] == "deniz@ornek.example"
    assert v["sehir"] == "Örnekşehir" and v["ulke"] == "Türkiye"
    assert v["parola"] == "" and v["tckn"] == ""
    assert v["maas"] == "Görüşmede konuşabiliriz." and v["onyazi"].startswith("Merhaba")
    assert v["iys"] is False


def test_unknown_button_stops(tmp_path):
    report, st = asyncio.run(_run_fill("unknown_button.html", tmp_path))
    assert report["state"] == "needs_user"
    assert st["clicks"] == 0 and st["submitted"] == 0
    assert st["v"]["n"] == "Deniz Örnek"


def test_prepare_url_and_site():
    from app.apply.filler import prepare_url, site_of

    assert prepare_url("https://jobs.lever.co/acme/123-abc") == "https://jobs.lever.co/acme/123-abc/apply"
    assert prepare_url("https://apply.workable.com/acme/j/ABC123/") == "https://apply.workable.com/acme/j/ABC123/apply/"
    assert prepare_url("https://boards.greenhouse.io/acme/jobs/1") == "https://boards.greenhouse.io/acme/jobs/1"
    assert site_of("https://www.linkedin.com/jobs/view/1") == "linkedin"
    assert site_of("https://www.kariyer.net/is-ilani/x") == "kariyernet"


def test_detect_lang():
    from app.apply.generate import detect_lang

    assert detect_lang("Ekibimize Python bilgisine sahip yazılım geliştirici arıyoruz.") == "tr"
    assert detect_lang("We are looking for a backend engineer with strong Python experience.") == "en"


# --- Paketler ve API -------------------------------------------------------------------

@pytest.fixture
def env(tmp_path, monkeypatch):
    from app.apply import generate, packets
    from app.ai import grounding
    from app.config import settings
    from app.knowledge import store
    from app.live import sessions
    from app.platform import db as platform_db
    from app.platform import retention

    platform_db.set_db_path(str(tmp_path / "t.db"))
    monkeypatch.setattr(platform_db, "default_data_dir", lambda: tmp_path / "data")
    monkeypatch.setattr(settings, "BROWSER_PROFILE_DIR", str(tmp_path / "profile"))
    monkeypatch.setattr(settings, "AUTH_REQUIRED", False)
    monkeypatch.setattr(sessions, "HEADLESS", True)
    monkeypatch.setattr(packets, "_hook_registered", False)
    monkeypatch.setattr(packets, "_store_override", None)
    monkeypatch.setattr(retention, "_sent_hooks", [])
    from app.platform import portability

    monkeypatch.setattr(portability, "_sections", dict(portability._sections))  # kayıt diğer testlere sızmasın
    store.add_document("hayat.md", LIFE_DOC.encode())

    calls = []

    async def fake_run_task(task, system, prompt, schema=None, **kw):
        calls.append(task)
        if task == "cv":
            return {"lang": "tr", "headline": "Backend Geliştirici",
                    "summary": "Python ve Django ile Hal Takip uygulamasını geliştirdim. Google'da 5 yıl çalıştım.",
                    "experience": [{"title": "Stajyer Backend Geliştirici", "org": "Kuzey Yazılım",
                                    "dates": "2022-2023", "bullets": [
                                        "Python ve Django ile Hal Takip uygulamasını geliştirdim.",
                                        "UYDURMA: Kubernetes kümesi yönettim."]},
                                   {"title": "CTO", "org": "Uydurma Holding", "dates": "2019",
                                    "bullets": ["Her şeyi yönettim."]},
                                   {"title": "Stajyer", "org": "SahteElektroMakina", "dates": "2022",
                                    "bullets": ["Otomasyon yazılımı geliştirdim."]}],
                    "projects": [], "skills": [{"group": "Diller", "items": ["Python", "Django", "Rust"]}],
                    "education": [{"school": "Örnekşehir Üniversitesi", "degree": "Bilgisayar Mühendisliği",
                                   "dates": "2024"}]}
        if task == "cover_letter":
            return "Merhaba,\nHal Takip uygulamasını Python ile geliştirdim. UYDURMA: NASA'da çalıştım.\nDeniz Örnek"
        if task == "answers":
            return {"answers": [{"key": "why_company", "question": "Neden?", "answer": "Backend işleri ilgimi çekiyor."},
                                {"key": "salary", "question": "Maaş?", "answer": "Görüşmede konuşabiliriz."}]}
        raise AssertionError(task)

    async def fake_finalize(text, kind, lang, context="", corpus_text=None):
        sents = grounding.split_sentences(text)
        bad = {i: "" for i, s in enumerate(sents) if "UYDURMA" in s.text or "Google" in s.text}
        out = grounding._rebuild(text, sents, bad)
        return {"text": out, "grounding": {"removed": [{"text": sents[i].text, "reasons": ["desteksiz"]} for i in bad]},
                "style": {"dropped": []}, "passed": not bad}

    monkeypatch.setattr(generate, "run_task", fake_run_task)
    monkeypatch.setattr(grounding, "finalize_text", fake_finalize)
    pushes = []
    from app.platform import push

    monkeypatch.setattr(push, "send_push", lambda t, b, url="/": pushes.append((t, b, url)) or 1)
    e = type("E", (), {})()
    e.tmp, e.calls, e.pushes = tmp_path, calls, pushes
    yield e
    platform_db.set_db_path(None)


@pytest.fixture
def client(env):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.apply import routes
    from app.jobs.models import JobPosting, JobStore
    from app.platform import db as platform_db

    store = JobStore(platform_db.default_db_path())
    asyncio.run(store.init())
    jobs = [JobPosting(source="manual", external_id="1", url=(FIX / "multistep_modal.html").as_uri(),
                       title="Junior Backend Geliştirici", company="Mavi Bulut Yazılım A.Ş.",
                       description="Ekibimize Python ve Django bilen geliştirici arıyoruz."),
            JobPosting(source="manual", external_id="2", url="https://example.invalid/2",
                       title="Backend Developer", company="Örnek Teknoloji Ltd. Şti.",
                       description="We are looking for a backend developer.")]
    asyncio.run(store.upsert(jobs))
    app = FastAPI()
    routes.include(app)
    routes.init()
    with TestClient(app) as c:
        c.jobs = jobs
        c.store = store
        yield c
        for s in c.get("/api/live/sessions").json():
            c.delete(f"/api/live/{s['id']}")


def _wait_packet(client, job_id, status=("ready", "failed"), timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        p = client.get(f"/api/jobs/{job_id}/packet").json()
        if p.get("status") in status:
            return p
        time.sleep(0.3)
    raise AssertionError("paket zaman aşımı")


def test_applicant_roundtrip_and_no_secrets(client, env):
    r = client.put("/api/applicant", json={"values": {"first_name": "Deniz", "email": "deniz@ornek.example",
                                                       "bilinmeyen": "x"}})
    assert r.status_code == 200 and r.json()["values"]["first_name"] == "Deniz"
    assert "bilinmeyen" not in r.json()["values"]
    assert client.put("/api/applicant", json={"values": {"password": "x"}}).status_code == 422
    assert client.put("/api/applicant", json={"values": {"tc": "1"}}).status_code == 422
    assert (env.tmp / "data/profile/applicant.json").exists()
    keys = {f["key"] for f in client.get("/api/applicant").json()["fields"]}
    assert {"first_name", "middle_name", "last_name", "email", "phone", "city", "postal_code", "country",
            "linkedin", "github", "portfolio"} <= keys


def test_packet_generation_grounded(client, env):
    client.put("/api/applicant", json={"values": APPLICANT})
    job = client.jobs[0]
    r = client.post(f"/api/jobs/{job.id}/packet")
    assert r.status_code == 200 and r.json()["status"] == "generating"
    p = _wait_packet(client, job.id)
    assert p["status"] == "ready", p.get("error")
    cv = p["cv"]
    assert [e["org"] for e in cv["experience"]] == ["Kuzey Yazılım"]
    assert cv["experience"][0]["bullets"] == ["Python ve Django ile Hal Takip uygulamasını geliştirdim."]
    assert "Google" not in cv["summary"]
    assert cv["skills"][0]["items"] == ["Python", "Django"]
    removed = " ".join(x["text"] for x in p["removed"])
    assert "Uydurma Holding" in removed and "Rust" in removed and "NASA" in removed
    assert "SahteElektroMakina" in removed and "Otomasyon yazılımı geliştirdim." in removed
    assert "rewrites" in p
    assert "NASA" not in p["cover_letter"] and "Hal Takip" in p["cover_letter"]
    assert p["cover_letter"].endswith("Saygılarımla,\nDeniz Örnek")
    assert p["lang"] == "tr"
    pdf = client.get(f"/api/packets/{p['id']}/cv.pdf")
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    assert p["cv_info"]["fits_one_page"]
    from pypdf import PdfReader
    import io

    reader = PdfReader(io.BytesIO(pdf.content))
    assert len(reader.pages) == 1
    text = reader.pages[0].extract_text()
    assert "Deniz" in text and "deniz@ornek.example" in text
    # diğer hatlara arayüz
    from app.apply.packets import ensure_packet, get_packet_for_job

    g = get_packet_for_job(job.id)
    for k in ("id", "job_id", "status", "lang", "cv_path", "cover_letter", "answers", "company", "title",
              "created_at", "applied_at"):
        assert k in g
    assert asyncio.run(ensure_packet(job.id))["id"] == g["id"]


def test_packet_patch_warns_but_keeps_user_text(client, env):
    job = client.jobs[0]
    client.post(f"/api/jobs/{job.id}/packet")
    p = _wait_packet(client, job.id)
    r = client.patch(f"/api/packets/{p['id']}", json={"cover_letter": "Rust ile 7 yıl çalıştım.",
                                                      "answers": [{"key": "salary", "answer": "X", "source": "profile"}]})
    body = r.json()
    assert body["cover_letter"] == "Rust ile 7 yıl çalıştım." and body["user_edited"]
    assert body["edit_warnings"]


def test_duplicate_company_and_double_apply(client, env):
    from app.platform.applications import insert_records, list_applications

    insert_records([{"company": "ÖRNEK TEKNOLOJİ A.Ş.", "position": "Stajyer", "source_ref": "x:1"}])
    job = client.jobs[1]
    client.post(f"/api/jobs/{job.id}/packet")
    p = _wait_packet(client, job.id)
    assert p["company_duplicate"] and any("daha önce" in w for w in p["warnings"])
    r = client.post(f"/api/packets/{p['id']}/fill", json={})
    assert r.status_code == 409 and "onayla" in r.json()["detail"]
    # elle başvuruldu bildirimi
    r = client.post(f"/api/packets/{p['id']}/applied")
    assert r.json()["status"] == "applied" and r.json()["applied_at"]
    assert asyncio.run(client.store.get(job.id)).status.value == "applied"
    assert any(a["source_ref"] == f"job:{job.id}" for a in list_applications())
    assert env.pushes
    # aynı ilana ikinci kez: paket de doldurma da engellenir
    assert client.post(f"/api/jobs/{job.id}/packet").status_code == 409
    assert client.post(f"/api/packets/{p['id']}/fill", json={"confirm_company_duplicate": True}).status_code == 409


def test_company_history_from_companies_table(env):
    from app.apply.packets import company_history, normalize_company
    from app.platform import db as platform_db

    con = sqlite3.connect(platform_db.default_db_path())
    con.execute("CREATE TABLE IF NOT EXISTS companies (id TEXT, name TEXT, application_status TEXT, updated_at TEXT)")
    con.execute("INSERT INTO companies VALUES ('c1', 'Kuzey Bilişim Teknolojileri A.Ş.', 'applied', '2026-01-02')")
    con.commit()
    con.close()
    assert normalize_company("Kuzey Bilişim Teknolojileri A.Ş.") == normalize_company("kuzey")
    assert company_history("Kuzey Ltd.")[0]["source"] == "companies"
    assert company_history("Güney") == []


def test_retention_keeps_applied_packet_cvs(client, env, monkeypatch):
    import os

    from app.platform import retention

    monkeypatch.setattr(retention, "default_data_dir", lambda: env.tmp / "data")

    from app.apply import packets
    from app.platform.retention import cleanup_cvs

    job = client.jobs[0]
    client.post(f"/api/jobs/{job.id}/packet")
    p = _wait_packet(client, job.id)
    d = packets.packets_dir()
    old = d / "eski.pdf"
    old.write_bytes(b"%PDF")
    past = time.time() - 40 * 86400
    for f in (old, Path(p["cv_path"])):
        os.utime(f, (past, past))
    client.post(f"/api/packets/{p['id']}/applied")
    removed = cleanup_cvs(30)
    assert str(old) in removed
    assert Path(p["cv_path"]).exists()


# --- Canlı görünüm (headless screencast, tmp profil) ------------------------------------

def _wait_state(client, sid, states, timeout=40):
    end = time.time() + timeout
    info = {}
    while time.time() < end:
        info = client.get(f"/api/live/{sid}").json()
        if info.get("state") in states:
            return info
        time.sleep(0.3)
    raise AssertionError(f"durum gelmedi: {info}")


def test_live_fill_stream_tap_and_detect_applied(client, env, monkeypatch, caplog):
    from app.config import settings
    from app.platform import auth

    client.put("/api/applicant", json={"values": APPLICANT})
    job = client.jobs[0]
    client.post(f"/api/jobs/{job.id}/packet")
    p = _wait_packet(client, job.id)
    r = client.post(f"/api/packets/{p['id']}/fill", json={})
    assert r.status_code == 200, r.text
    sid = r.json()["session_id"]
    info = _wait_state(client, sid, ("ready", "needs_user"))
    assert info["state"] == "ready", info
    assert info["report"]["uploaded_cv"], info["report"]
    assert any(t == "Form hazır" for t, _, _ in env.pushes)
    assert any(s["id"] == sid for s in client.get("/api/live/sessions").json())

    # token doğrulaması
    monkeypatch.setattr(settings, "AUTH_REQUIRED", True)
    monkeypatch.setattr(auth, "user_for_token", lambda t: {"id": 1, "is_admin": 1} if t == "iyi-token" else None)
    from starlette.websockets import WebSocketDisconnect

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(f"/api/live/{sid}?token=kotu") as ws:
            ws.receive_text()

    caplog.set_level(logging.DEBUG)
    with client.websocket_connect(f"/api/live/{sid}?token=iyi-token") as ws:
        first = json.loads(ws.receive_text())
        assert first["type"] == "state"
        frame = None
        for _ in range(20):
            m = ws.receive()
            if m.get("bytes"):
                frame = m["bytes"]
                break
        assert frame and frame[:2] == b"\xff\xd8"  # JPEG
        ws.send_text(json.dumps({"type": "text", "value": "GIZLI-PAROLA-123"}))
        ws.send_text(json.dumps({"type": "key", "key": "Tab"}))
        ws.send_text(json.dumps({"type": "scroll", "dy": 100}))
        # Kullanıcı "Submit application" butonuna dokunur (fixture'da sabit konumda).
        ws.send_text(json.dumps({"type": "tap", "x": 0.5, "y": 850 / 900}))
        info = _wait_state(client, sid, ("applied",))
    assert "GIZLI-PAROLA-123" not in caplog.text
    pk = client.get(f"/api/packets/{p['id']}").json()
    assert pk["status"] == "applied"
    from app.platform.applications import list_applications

    assert any(a["source_ref"] == f"job:{job.id}" for a in list_applications())
    assert client.delete(f"/api/live/{sid}").status_code == 200
    _wait_state(client, sid, ("closed",))


def test_live_login_session_and_idle_close(client, env, monkeypatch):
    from app.automation.browser import BrowserBusy, browser_session
    from app.live import sessions

    monkeypatch.setitem(sessions.LOGIN_URLS, "linkedin", (FIX / "unknown_button.html").as_uri())
    r = client.post("/api/live/login", json={"site": "linkedin"})
    assert r.status_code == 200, r.text
    sid = r.json()["session_id"]
    _wait_state(client, sid, ("waiting_user",))

    # oturum açıkken tarayıcı profili kilitli
    async def try_lock():
        async with browser_session(headless=True, lock_timeout=0.5):
            pass

    with pytest.raises(BrowserBusy):
        asyncio.run(try_lock())
    assert client.post("/api/live/login", json={"site": "bilinmeyen"}).status_code == 422
    monkeypatch.setattr(sessions, "idle_seconds", lambda kind="fill": 0.5)
    _wait_state(client, sid, ("closed",), timeout=15)


# --- Koordinatör bulguları (e2e) ----------------------------------------------------------

def test_check_click_submitter_next_needs_step_indicator():
    assert check_click({"text": "Devam", "submitter": True, "stepped": False}, "next")
    assert check_click({"text": "Next", "submitter": True}, "next")
    assert check_click({"text": "İleri", "submitter": True, "stepped": True}, "next") is None
    assert check_click({"text": "Başvur", "submitter": True, "stepped": True}, "next")


def test_single_page_submitter_devam_not_clicked(tmp_path):
    report, st = asyncio.run(_run_fill("single_submit_devam.html", tmp_path))
    assert st["submitted"] == 0
    assert report["state"] == "needs_user" and "gönderici" in report["reason"]
    assert st["v"]["ad"] == "Deniz"


def test_stepped_submitter_next_clicked_but_final_never(tmp_path):
    async def run():
        from playwright.async_api import async_playwright

        from app.apply.filler import fill_form

        async with async_playwright() as pw:
            b = await pw.chromium.launch(headless=True)
            try:
                page = await b.new_page()
                await page.goto((FIX / "stepped_submit_next.html").as_uri())
                rep = await fill_form(page, APPLICANT, PACKET, {}, pause=0.1)
                st = await page.evaluate("() => ({steps: window.__steps, final: window.__final, "
                                         "ep: document.getElementById('ep').value})")
                return rep, st
            finally:
                await b.close()

    rep, st = asyncio.run(run())
    assert st["steps"] == 1 and st["final"] == 0
    assert rep["state"] == "ready" and st["ep"] == "deniz@ornek.example"


def test_proper_nouns_first_word_candidates():
    from app.ai.grounding import proper_nouns

    assert proper_nouns("SahteElektroMakina otomasyon yaptı.") == ["SahteElektroMakina"]
    assert proper_nouns("KuzeyBulutPartner'da stajyerim.") == ["KuzeyBulutPartner"]
    assert proper_nouns("Kuzey Yazılım ile çalıştım.") == ["Kuzey Yazılım"]
    assert proper_nouns("Python ile yazdım.") == []
    assert proper_nouns("Merhaba, Ali.") == ["Ali"]


def test_entity_ok_exact_or_stem():
    from app.ai import grounding
    from app.apply.generate import _entity_ok

    c = grounding.Corpus("Kuzey Yazılım'da staj. KuzeyBulutPartner şirketinde çalıştım.")
    assert _entity_ok("KuzeyBulutPartner'da", c) and _entity_ok("Kuzey Yazılım", c)
    assert not _entity_ok("SahteElektroMakina", c)


def test_enforce_grounding_reports_round_removed_and_rewrites(monkeypatch):
    from app.ai import grounding, router

    async def fake_check(text, corpus_text=None, context=""):
        out = []
        for i, s in enumerate(grounding.split_sentences(text)):
            c = grounding.SentenceCheck(index=i, text=s.text)
            c.verdict = "unsupported" if "UYDURMA" in s.text else "supported"
            if "UYDURMA" in s.text:
                c.reasons = ["desteksiz"]
            out.append(c)
        return out

    async def fake_run(task, system, prompt, schema=None, **kw):
        return {"rewrites": [{"i": 1, "text": "Python ile çalıştım."}]}  # 2. cümle için yeniden yazım yok

    monkeypatch.setattr(grounding, "check_grounding", fake_check)
    monkeypatch.setattr(router, "run_task", fake_run)
    rep = asyncio.run(grounding.enforce_grounding(
        "İyi bir cümle. UYDURMA bir. UYDURMA iki.", "cv", corpus_text="x"))
    assert rep.rewrites == [{"from": "UYDURMA bir.", "to": "Python ile çalıştım.", "reasons": ["desteksiz"]}]
    assert [r["text"] for r in rep.removed] == ["UYDURMA iki."]
    assert "UYDURMA" not in rep.text and "Python ile çalıştım." in rep.text


def test_cv_header_display_name_and_decoded_link():
    from app.apply.cvpdf import build_document

    a = dict(APPLICANT, linkedin="https://www.linkedin.com/in/deniz-%C3%B6rnek/", cv_display_name="Deniz Ö.")
    doc = build_document({}, a, "tr")
    assert doc.person["name"] == "Deniz Ö."
    li = doc.person["links"][0]
    assert li["text"] == "www.linkedin.com/in/deniz-örnek" and "%C3%B6" in li["url"]
    assert build_document({}, APPLICANT, "tr").person["name"] == "Deniz Örnek"


def test_check_click_last_step_submitter_refused():
    m = {"text": "Devam", "submitter": True, "stepped": True}
    assert check_click(dict(m, step_current=3, step_total=3), "next")
    assert check_click(dict(m, step_current=100, step_total=100), "next")
    assert check_click(dict(m, step_current=2, step_total=3), "next") is None
    assert check_click({"text": "Devam", "submitter": False, "stepped": True, "step_current": 3,
                        "step_total": 3}, "next") is None  # gönderici değilse son adım kuralı uygulanmaz


def test_last_step_submitter_devam_not_clicked(tmp_path):
    report, st = asyncio.run(_run_fill("last_step_submit_devam.html", tmp_path))
    assert st["submitted"] == 0
    assert report["state"] == "needs_user" and "Son adım" in report["reason"]


def test_cover_signature_split_and_attach():
    from app.apply.generate import attach_signature, split_signature

    body, closing = split_signature("Merhaba,\nBir cümle.\n\nSaygılarımla,\nDeniz Örnek")
    assert body == "Merhaba,\nBir cümle." and closing == "Saygılarımla,"
    body, closing = split_signature("Hello,\nA sentence.\nDeniz Örnek")
    assert body == "Hello,\nA sentence." and closing == ""
    assert attach_signature("Hi.", "", "Deniz Ö.", "en") == "Hi.\n\nBest regards,\nDeniz Ö."
    assert attach_signature("Selam.", "Saygılarımla", "D", "tr").endswith("Saygılarımla,\nD")


def test_cover_signature_not_grounded(monkeypatch, env):
    from app.ai import grounding
    from app.apply import generate

    seen = []

    async def fin(text, kind, lang, context="", corpus_text=None):
        seen.append(text)
        return {"text": text, "grounding": {"removed": []}, "style": {"dropped": []}, "passed": True}

    async def rt(task, system, prompt, schema=None, **kw):
        return "Merhaba,\nPython ile çalıştım.\n\nSaygılarımla,\nYanlış İsim"

    monkeypatch.setattr(grounding, "finalize_text", fin)
    monkeypatch.setattr(generate, "run_task", rt)
    job = type("J", (), {"title": "T", "company": "C", "location": "", "remote": None, "salary": "",
                         "description": ""})()
    out, _ = asyncio.run(generate.generate_cover_letter(job, "tr", "Deniz Örnek"))
    assert out.endswith("Saygılarımla,\nDeniz Örnek") and "Yanlış İsim" not in out
    assert all("Saygılarımla" not in s and "Yanlış" not in s for s in seen)


def test_applicant_portability_roundtrip(env, monkeypatch):
    from app.apply import applicant
    from app.platform import portability

    monkeypatch.setattr(portability, "_sections", dict(portability._sections))
    applicant.register_portability()
    assert "basvuran_bilgileri" in portability._sections
    applicant.set_applicant({"first_name": "Deniz", "email": "deniz@ornek.example"})
    files = applicant.export_section()
    data = json.loads(files["basvuran_bilgileri.json"])
    assert data["first_name"] == "Deniz"
    assert not any(k in data for k in ("password", "sifre", "tc", "tckn"))
    applicant.set_applicant({"first_name": "Başka"})
    evil = dict(data, password="x", tckn="1", first_name="Deniz")
    assert applicant.import_section({"basvuran_bilgileri.json": json.dumps(evil).encode()}) == 1
    after = applicant.get_applicant()
    assert after["first_name"] == "Deniz" and "password" not in after and "tckn" not in after
    stored = json.loads(applicant.path().read_text(encoding="utf-8"))
    assert "password" not in stored and "tckn" not in stored


def test_live_info_kind_mapped_to_apply():
    from app.live.sessions import LiveSession
    assert LiveSession("fill", "https://x", site="y").info()["kind"] == "apply"
    assert LiveSession("login", "https://x", site="linkedin").info()["kind"] == "login"
