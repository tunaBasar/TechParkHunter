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
    from app.platform import db as platform_db
    from app.platform import retention

    platform_db.set_db_path(str(tmp_path / "t.db"))
    monkeypatch.setattr(platform_db, "default_data_dir", lambda: tmp_path / "data")
    monkeypatch.setattr(settings, "BROWSER_PROFILE_DIR", str(tmp_path / "profile"))
    monkeypatch.setattr(settings, "AUTH_REQUIRED", False)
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
    # tek standart imza: Başvuran bilgilerinden ad, e-posta, telefon (girildiği için)
    assert p["cover_letter"].endswith("Saygılarımla,\nDeniz Örnek\ndeniz@ornek.example\n+90 555 000 00 00")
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
    # elle başvuruldu bildirimi
    r = client.post(f"/api/packets/{p['id']}/applied")
    assert r.json()["status"] == "applied" and r.json()["applied_at"]
    assert asyncio.run(client.store.get(job.id)).status.value == "applied"
    assert any(a["source_ref"] == f"job:{job.id}" for a in list_applications())
    assert env.pushes
    # aynı ilana ikinci kez: paket engellenir
    assert client.post(f"/api/jobs/{job.id}/packet").status_code == 409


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







# --- Koordinatör bulguları (e2e) ----------------------------------------------------------

def test_check_click_submitter_next_needs_step_indicator():
    assert check_click({"text": "Devam", "submitter": True, "stepped": False}, "next")
    assert check_click({"text": "Next", "submitter": True}, "next")
    assert check_click({"text": "İleri", "submitter": True, "stepped": True}, "next") is None
    assert check_click({"text": "Başvur", "submitter": True, "stepped": True}, "next")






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




# --- Toplu başvuruda ön yazı (WORKER_RULES "Toplu başvuruda Claude kullanımı") --------------------

def test_batch_packet_without_cover_letter_then_cover_letter_endpoint(client, env):
    from app.apply import packets as pk

    client.put("/api/applicant", json={"values": APPLICANT})
    job = client.jobs[0]
    # ön yazı ucu: paket yokken 409
    assert client.post(f"/api/jobs/{job.id}/packet/cover-letter").status_code == 409
    client.portal.call(lambda: pk.start_packet(job.id, include_cover_letter=False))
    p = _wait_packet(client, job.id)
    assert p["status"] == "ready" and p["cover_letter"] == ""
    assert "cover_letter" not in env.calls and env.calls.count("cv") == 1
    r = client.post(f"/api/jobs/{job.id}/packet/cover-letter")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["id"] == p["id"] and "Hal Takip" in body["cover_letter"] and "NASA" not in body["cover_letter"]
    assert env.calls.count("cover_letter") == 1 and env.calls.count("cv") == 1  # yalnız ön yazı görevi
    assert any("NASA" in x["text"] for x in body["removed"])
    # zaten varsa yeniden üretilmez
    assert client.post(f"/api/jobs/{job.id}/packet/cover-letter").status_code == 200
    assert env.calls.count("cover_letter") == 1
    assert client.post("/api/jobs/yok/packet/cover-letter").status_code in (404, 409)


def test_cover_letter_endpoint_limited_and_stop(client, env, monkeypatch):
    from datetime import datetime, timedelta, timezone

    from app.ai.providers.base import ProviderLimited
    from app.apply import generate
    from app.apply import packets as pk

    job = client.jobs[0]
    client.portal.call(lambda: pk.start_packet(job.id, include_cover_letter=False))
    _wait_packet(client, job.id)

    async def limited(*a, **k):
        raise ProviderLimited(datetime.now(timezone.utc) + timedelta(hours=1), "claude")

    monkeypatch.setattr(generate, "generate_cover_letter", limited)
    # ProviderLimited uçtan aynen çıkar; main.py'deki genel işleyici onu 409 yapar
    with pytest.raises(ProviderLimited):
        client.post(f"/api/jobs/{job.id}/packet/cover-letter")
    from app.main import app as main_app

    assert ProviderLimited in main_app.exception_handlers
    assert pk.get_packet_for_job(job.id)["cover_letter"] == ""

    started = []

    async def hang(*a, **k):
        started.append(1)
        await asyncio.sleep(3600)

    monkeypatch.setattr(generate, "generate_cover_letter", hang)

    async def go():
        t = asyncio.create_task(pk.cover_letter_for_job(job.id))
        for _ in range(100):
            if started:
                break
            await asyncio.sleep(0.01)
        assert pk.stop_cover_letters() is True
        with pytest.raises(asyncio.CancelledError):
            await t

    client.portal.call(go)
    assert pk.get_packet_for_job(job.id)["cover_letter"] == ""
    assert pk.stop_cover_letters() is False


def test_packet_write_not_blocked_by_open_async_transaction(env):
    """Olay döngüsünde bloklayan sqlite3 yazımı, aiosqlite'ın execute-commit arası açık işlemini
    bekleyip 15 sn "database is locked" verirdi. Yazım iş parçacığına alındı: döngü commit'i işler."""
    import aiosqlite

    from app.apply import packets as pk
    from app.jobs.models import JobStore
    from app.platform import db as platform_db

    path = platform_db.default_db_path()

    async def scenario():
        await JobStore(path).init()
        pk.init()
        with pk.connect() as c:
            c.execute("INSERT INTO packets (id, job_id, status, created_at, updated_at) "
                      "VALUES ('pk-lock','j1','generating','t','t')")
        async with aiosqlite.connect(path) as db:
            await db.execute("UPDATE jobs SET status='new' WHERE id='yok'")
            await db.execute("CREATE TABLE IF NOT EXISTS _tmp_lock (x)")  # yazma kilidini al
            await db.execute("INSERT INTO _tmp_lock VALUES (1)")

            async def commit_later():
                await asyncio.sleep(0.3)
                await db.commit()

            t0 = time.monotonic()
            await asyncio.gather(pk._aupdate("pk-lock", status="applied"), commit_later())
            return time.monotonic() - t0

    elapsed = asyncio.run(scenario())
    assert elapsed < 5
    assert pk.get_packet("pk-lock")["status"] == "applied"
