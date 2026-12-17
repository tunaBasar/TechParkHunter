"""ATS motoru, ilana özel CV seçimi, PDF üretimi ve ilan API'sinin testleri."""

import asyncio
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.ats.engine import extract_skills, fold, required_years, score_job, split_sections
from app.cv.inventory import InventoryError, inventory_skills, load_inventory, tailor
from app.jobs.models import JobPosting, JobStore
from app.jobs.sources import html_to_text, title_allowed

EXAMPLE_INV = Path(__file__).parents[1] / "app" / "cv" / "cv_inventory.example.yaml"

GO_JD = """Junior Backend Developer (Golang)
We are looking for a Junior Backend Developer in Izmir (hybrid).
Requirements:
- 1+ years of experience with Golang
- Experience with Postgres and Redis
- Docker, Kubernetes
Nice to have:
- Kafka
- AWS
"""


# --- ATS motoru -------------------------------------------------------------


def test_fold_handles_turkish():
    assert fold("İSTANBUL Ağır Şimşek Yapay Zekâ") == "istanbul agir simsek yapay zeka"


@pytest.mark.parametrize("text,expected,absent", [
    ("Java 17, Spring Boot, PostgreSQL", {"java", "spring_boot", "postgresql", "sql"}, {"javascript"}),
    ("JavaScript and Node.js", {"javascript", "nodejs"}, {"java"}),
    ("We use Go and gRPC", {"go", "grpc"}, set()),
    ("Let's go live next week", set(), {"go"}),
    ("C#, ASP.NET Core, Entity Framework", {"csharp", "aspnet", "dotnet", "ef_core"}, set()),
    ("REST API ve mikroservis mimarisi", {"rest", "microservices"}, set()),
    ("the rest of the team", set(), {"rest"}),
    ("PostgreSQL deneyimi", {"postgresql"}, {"sql_server"}),
])
def test_extract_skills(text, expected, absent):
    found = extract_skills(text)
    assert expected <= found
    assert not (absent & found)


def test_sections_and_years():
    req, pref = split_sections(GO_JD)
    assert "Golang" in req and "Kafka" in pref and "Kafka" not in req
    assert required_years("3+ years of professional experience with Java") == 3
    assert required_years("En az 2 yıl deneyimli") == 2
    assert required_years("Founded 20 years ago") is None


def test_score_job_separates_addable_and_missing():
    cv = "Java, Spring Boot, PostgreSQL, Docker"
    inventory = extract_skills(cv + " Go Redis Kafka")
    r = score_job(GO_JD, cv, inventory, title="Junior Backend Developer (Golang)", location="İzmir")
    assert "postgresql" in r.matched
    assert {"go", "redis"} <= set(r.missing_in_cv_but_in_inventory)
    assert "kubernetes" in r.missing_entirely
    assert "kafka" in r.job_skills_preferred
    assert not any("deneyim" in s or "Kıdemli" in s for s in r.signals)


@pytest.mark.parametrize("title,location,text,signal", [
    ("Senior Backend Engineer", "Remote", "Java", "Kıdemli"),
    ("Backend Developer", "İstanbul, Hibrit", "Java Spring", "İstanbul"),
    ("Backend Developer", "Remote", "Java. 6+ years of experience required.", "6+ yıl"),
    ("Backend Developer", "Canada Only", "Java", "Canada"),
    ("Backend Developer", "Remote", "Java. Fluent German is required.", "german"),
    ("Backend Developer", "USA", "Java Spring", "USA"),
])
def test_signals_are_informational(title, location, text, signal):
    """Eski eleyici kurallar artık yalnızca sinyal: puanı düşürmez, ilanı elemez."""
    r = score_job(f"{title}\n{text}", "Java Spring Boot", None, title=title, location=location)
    assert any(signal.lower() in s.lower() for s in r.signals), r.signals
    neutral = score_job(f"Backend Developer\n{text.split('.')[0]}", "Java Spring Boot", None,
                        title="Backend Developer", location="Remote")
    assert r.score == neutral.score
    assert not hasattr(r, "knockouts")


def test_no_preference_rules_in_engine():
    """Kişiye özel kurallar (eski işveren, aday deneyim yılı) kodda yok."""
    import app.ats.engine as engine

    src = Path(engine.__file__).read_text(encoding="utf-8")
    assert "i2i" not in src and "CANDIDATE_EXPERIENCE_YEARS" not in src


def test_remote_istanbul_and_worldwide_have_no_location_signal():
    for loc in ("Remote (İstanbul)", "Anywhere in the World", "Türkiye"):
        r = score_job("Backend Developer\nJava Spring Boot", "Java Spring Boot", None,
                      title="Backend Developer", location=loc)
        assert not r.signals, (loc, r.signals)


def test_few_skills_do_not_produce_perfect_score():
    r = score_job("Engineer\nWe use Python.", "Python", None, title="Engineer")
    assert r.score < 70
    assert r.low_confidence


# --- CV envanteri ve seçim --------------------------------------------------


def test_example_inventory_loads():
    inv = load_inventory(EXAMPLE_INV)
    assert {"java", "spring_boot", "kafka", "csharp"} <= inventory_skills(inv)


def test_base_cv_contains_every_bullet():
    inv = load_inventory(EXAMPLE_INV)
    doc = tailor(inv, "", "en")
    assert {"acme_api", "acme_ci", "acme_ml"} <= set(doc.selection["bullets"])
    # "extra" beceriler ilan istemedikçe beceri listesinde görünmez.
    assert all("MSSQL" not in items for _, items in doc.skills)


def test_tailor_for_dotnet_job_picks_relevant_content_only_from_inventory():
    inv = load_inventory(EXAMPLE_INV)
    jd = "Junior .NET Developer\nRequirements: C#, ASP.NET Core, Entity Framework, MSSQL, REST"
    doc = tailor(inv, jd, "en")
    text = doc.to_text()
    assert doc.headline == "Backend Developer | C#/.NET"
    assert doc.selection["projects"][0] == "clinic"
    assert "MSSQL" in text and "Entity Framework Core" in text
    assert "acme_ml" not in doc.selection["bullets"]  # ilgisiz öncelik-3 madde atlandı
    # Tüm madde metinleri envanterden birebir gelir (yeni cümle yok).
    inventory_sentences = {b["en"] for e in inv["experience"] + inv["projects"] for b in e["bullets"]}
    for entry in doc.experience + doc.projects:
        for _, bullet in entry.bullets:
            assert bullet in inventory_sentences


def test_tailor_mirrors_job_spelling_for_ats():
    inv = load_inventory(EXAMPLE_INV)
    doc = tailor(inv, GO_JD, "en")
    langs = dict(doc.skills)["Languages"]
    assert "Go (Golang)" in langs
    assert langs.index("Go (Golang)") < langs.index("C#")  # eşleşenler öne


def test_tailor_rejects_unknown_override_ids():
    inv = load_inventory(EXAMPLE_INV)
    with pytest.raises(InventoryError):
        tailor(inv, GO_JD, "en", overrides={"bullets": ["acme_api", "made_up_bullet"]})


def test_tailored_score_is_not_lower_than_base():
    inv = load_inventory(EXAMPLE_INV)
    skills = inventory_skills(inv)
    jd = "Junior .NET Developer\nRequirements: C#, ASP.NET Core, Entity Framework, MSSQL"
    base = score_job(jd, tailor(inv, "", "en").to_text(), skills, title="Junior .NET Developer")
    tailored = score_job(jd, tailor(inv, jd, "en").to_text(), skills, title="Junior .NET Developer")
    assert tailored.score >= base.score


@pytest.mark.skipif(shutil.which("pdftotext") is None or shutil.which("pdfinfo") is None, reason="poppler (pdftotext/pdfinfo) yok")
def test_rendered_pdf_is_one_page_and_ats_readable(tmp_path):
    from app.cv.render import render_pdf

    inv = load_inventory(EXAMPLE_INV)
    out = tmp_path / "cv.pdf"
    doc, info = asyncio.run(render_pdf(inv, out, GO_JD, "en"))
    assert info["fits_one_page"]
    pages = subprocess.run(["pdfinfo", str(out)], capture_output=True, text=True).stdout
    assert re.search(r"^Pages:\s+1$", pages, re.M), pages
    text = subprocess.run(["pdftotext", str(out), "-"], capture_output=True, text=True).stdout
    # ATS'nin PDF'ten çıkardığı metin, puanladığımız metinle aynı becerileri içermeli.
    assert extract_skills(text) >= extract_skills(doc.to_text()) - {"cloud"}
    assert "Built REST APIs with Spring Boot and PostgreSQL." in " ".join(text.split())


# --- Kaynaklar ve depo -------------------------------------------------------


def test_title_filter_uses_word_boundaries():
    cfg = {"title_keywords": ["engineer", "developer", "intern"], "title_exclude": ["marketing"]}
    assert title_allowed("Backend Engineer", cfg)
    assert not title_allowed("International Expansion Associate", cfg)
    assert not title_allowed("Marketing Engineer", cfg)


def test_html_to_text_keeps_list_structure():
    text = html_to_text("<p>Requirements:</p><ul><li>Java</li><li>Kafka</li></ul>")
    assert "- Java" in text and "- Kafka" in text


def test_job_store_keeps_status_on_recollect(tmp_path):
    store = JobStore(str(tmp_path / "t.db"))
    job = JobPosting(source="remoteok", external_id="1", url="https://x", title="Backend Developer",
                     description="Java", ats_score=60)

    async def scenario():
        await store.init()
        await store.upsert([job])
        await store.update(job.id, {"status": "shortlisted", "notes": "iyi"})
        again = job.model_copy(update={"description": "Java Spring Boot Kafka", "ats_score": 70})
        assert await store.upsert([again]) == 0
        return await store.get(job.id)

    saved = asyncio.run(scenario())
    assert saved.status == "shortlisted" and saved.notes == "iyi"
    assert saved.ats_score == 70 and "Kafka" in saved.description


# --- API ------------------------------------------------------------------


def test_ats_check_endpoint(tmp_path):
    from app.api.deps import get_settings
    from app.api.routes import jobs
    from app.config import Settings

    settings = Settings(_env_file=None, DATA_DIR=str(tmp_path), CV_INVENTORY_PATH=str(EXAMPLE_INV))
    app = FastAPI()
    app.include_router(jobs.ats_router, prefix="/api/ats")
    app.dependency_overrides[get_settings] = lambda: settings
    client = TestClient(app)

    res = client.post("/api/ats/check", json={"text": GO_JD, "title": "Junior Backend Developer (Golang)",
                                             "location": "İzmir"})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["lang"] == "en"
    assert "Kubernetes" in body["tailored"]["missing_entirely_labels"]
    assert body["tailored"]["score"] >= body["base"]["score"]

    missing = Settings(_env_file=None, DATA_DIR=str(tmp_path), CV_INVENTORY_PATH=str(tmp_path / "yok.yaml"))
    app.dependency_overrides[get_settings] = lambda: missing
    assert client.post("/api/ats/check", json={"text": GO_JD}).status_code == 400


def test_job_detail_has_list_summary_fields(tmp_path):
    from app.api.deps import get_job_store
    from app.api.routes import jobs

    store = JobStore(str(tmp_path / "d.db"))
    ats = {"lang": "en", "base": {"score": 61},
           "tailored": {"score": 72, "signals": ["s"], "flags": ["f"],
                        "matched_labels": ["Java"], "missing_entirely_labels": ["Go"]}}
    job = JobPosting(source="remoteok", external_id="9", url="https://x", title="Backend",
                     description="d" * 900, ats_score=72, ats=ats)
    asyncio.run(store.init())
    asyncio.run(store.upsert([job]))
    app = FastAPI()
    app.include_router(jobs.router, prefix="/api/jobs")
    app.dependency_overrides[get_job_store] = lambda: store
    c = TestClient(app)
    detail = c.get(f"/api/jobs/{job.id}").json()
    listed = c.get("/api/jobs/").json()["jobs"][0]
    # ham alanlar aynen durur
    assert detail["ats"]["base"] == {"score": 61} and detail["ats"]["tailored"]["score"] == 72
    assert len(detail["description"]) == 900
    # listedeki özet ats alanları aynı adlarla detayda da var
    for key, val in listed["ats"].items():
        assert detail["ats"][key] == val
    assert detail["ats"]["score"] == 72 and detail["ats"]["matched"] == ["Java"]
    assert {k for k in listed if k != "ats"} <= set(detail)
