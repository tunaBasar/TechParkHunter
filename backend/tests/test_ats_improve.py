"""ATS "puanı arttır" adımı (WORKER_RULES 2026-12-16 11:55): base/potential/missing/packet.

Sahte kişi Deniz Yılmaz; gerçek sağlayıcı çağrılmaz.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from app.ats.engine import score_job, section_lines
from app.jobs import service
from app.jobs.models import JobPosting, JobStore

EXAMPLE_INV = Path(__file__).parents[1] / "app" / "cv" / "cv_inventory.example.yaml"

# Kullanıcının yüklediği CV.pdf metni (envanterden dar: Kafka, Docker, C# yok).
CV_PDF_TEXT = """Deniz Yılmaz
Backend Developer
deniz@example.com
Experience
Acme: Built REST APIs with Java, Spring Boot and PostgreSQL.
Skills: Java, Spring Boot, PostgreSQL, Git, Go, Python, Redis
"""
LIFE_DOC = ("Deniz Yılmaz. Acme'de Java, Spring Boot, PostgreSQL ve Git ile REST API yazdım. Python. "
            "Apache Kafka ile olay "
            "akışı kurdum. Docker ve GitHub Actions ile CI/CD hattı kurdum. Klinik projesinde C#, "
            "ASP.NET Core, Entity Framework Core ve MSSQL kullandım. Go ve Redis ile önbellek servisi.")

JOBS = {
    "A_java": ("Junior Backend Developer",
               "Junior Backend Developer\nRequirements: Java, Spring Boot, PostgreSQL, REST APIs, Docker, Git.\n"
               "Nice to have: Kafka, Kubernetes."),
    "B_dotnet": ("Junior .NET Developer",
                 "Junior .NET Developer\nRequirements: C#, ASP.NET Core, Entity Framework, MSSQL, REST.\n"
                 "Nice to have: Azure."),
    "C_go": ("Backend Engineer (Golang)",
             "Backend Engineer\nRequirements: Golang, gRPC, Redis, AWS, Terraform, Kubernetes, Docker.\n"
             "Nice to have: Python."),
}


@pytest.fixture
def ctx(monkeypatch, tmp_path):
    service._ctx_cache.clear()
    monkeypatch.setattr(service, "_cv_pdf_text", lambda p: CV_PDF_TEXT)
    return service.cv_context(str(EXAMPLE_INV), cv_path=str(tmp_path / "cv.pdf"), life_doc=LIFE_DOC)


def test_inline_nice_to_have_is_preferred():
    text = "Backend\nRequirements: Java, Docker.\nNice to have: Kafka, Kubernetes.\nTercihen: Azure"
    r = score_job(text, "Java Docker", set())
    assert "kafka" in r.job_skills_preferred and "kubernetes" in r.job_skills_preferred
    assert "azure" in r.job_skills_preferred
    assert {"java", "docker"} <= set(r.job_skills_required)
    kinds = [k for _, _, k in section_lines(text)]
    assert kinds[1] == "required" and kinds[2] == "preferred"


def test_base_without_cv_pdf_is_inventory(monkeypatch, tmp_path):
    service._ctx_cache.clear()
    c = service.cv_context(str(EXAMPLE_INV), cv_path=str(tmp_path / "yok.pdf"), life_doc="")
    ats = service.score_text(c, JOBS["A_java"][1], title=JOBS["A_java"][0])
    assert ats["base"]["source"] == "inventory"
    assert ats["v"] == service.ATS_VERSION


@pytest.mark.parametrize("key", list(JOBS))
def test_potential_beats_base_and_missing_is_not_added(ctx, key):
    title, jd = JOBS[key]
    ats = service.score_text(ctx, jd, title=title)
    assert ats["base"]["source"] == "cv_pdf"
    assert ats["potential"]["score"] > ats["base"]["score"], ats
    assert ats["potential"]["addable"]
    # Kişide olmayanlar eksik olarak kalır, eklenebilir listesine girmez.
    assert not set(ats["missing"]["skills"]) & set(ats["potential"]["addable"])
    if key == "C_go":
        assert {"aws", "terraform", "grpc", "kubernetes"} <= set(ats["missing"]["skills"])
        assert "docker" in ats["potential"]["addable"]


def _fake_cv(skills):
    return {"lang": "en", "headline": "Backend Developer",
            "summary": "Backend developer who built REST APIs with Java and Spring Boot.",
            "experience": [{"title": "Backend Intern", "org": "Acme", "dates": "2023",
                            "bullets": ["Built REST APIs with Java and Spring Boot."]}],
            "projects": [], "skills": [{"group": "Skills", "items": skills}],
            "education": []}


@pytest.mark.parametrize("key", list(JOBS))
def test_packet_cv_adds_addable_from_life_doc_and_is_scored(ctx, monkeypatch, key):
    from app.ai import grounding
    from app.apply import generate

    title, jd = JOBS[key]
    job = JobPosting(source="manual", external_id=key, url="https://example.invalid/" + key,
                     title=title, company="Örnek A.Ş.", description=jd)
    ats = service.score_text(ctx, service.job_text(job), title=title)
    addable = ats["potential"]["addable"] + ats["base"]["matched"]
    calls, prompts = [], []

    async def fake_run_task(task, system, prompt, schema=None, **kw):
        calls.append(task)
        prompts.append(prompt)
        return _fake_cv(["Java", "Spring Boot", "Go"])  # yazım addable becerileri ATLIYOR

    async def no_llm(*a, **k):
        raise AssertionError("paket CV yolunda ek yapay zeka çağrısı yok")

    monkeypatch.setattr(generate, "run_task", fake_run_task)
    monkeypatch.setattr(generate, "_corpus", lambda: LIFE_DOC)
    monkeypatch.setattr(grounding, "finalize_text", no_llm)
    cv, lang, removed, ai_calls = asyncio.run(generate.generate_cv(job, "en", addable=addable))
    assert ai_calls == 1 and calls == ["cv"]
    assert "ATS:" in prompts[0]  # addable zorunlu girdi
    text = generate.cv_text(cv)
    packet = service.score_packet_text(ctx, job, text, ai_calls, ats=ats)
    assert packet["score"] > ats["base"]["score"], (packet, ats["base"]["score"])
    assert packet["added"] and packet["ai_calls"] == 1
    # Eksikler (kişide yok) asla eklenmez.
    assert not set(ats["missing"]["skills"]) & set(packet["matched"])
    if key == "C_go":
        assert "Go (Golang)" in text  # ilanın yazımı aynalanır


def test_ensure_skills_only_adds_life_doc_facts():
    from app.apply.generate import ensure_skills

    out = ensure_skills([{"group": "Skills", "items": ["Java"]}], ["kafka", "aws"],
                        "Requirements: Kafka, AWS", "Apache Kafka ile olay akışı kurdum.", "en")
    items = out[0]["items"]
    assert any("Kafka" in i for i in items) and not any("AWS" in i for i in items)


def test_ats_score_rule_and_upsert_keeps_packet(ctx, tmp_path):
    title, jd = JOBS["A_java"]
    job = JobPosting(source="manual", external_id="a", url="https://example.invalid/a", title=title,
                     description=jd)
    scored = service.score_posting(ctx, job)
    assert scored.ats_score == scored.ats["base"]["score"]
    ats = {**scored.ats, "packet": {"score": 99, "added_labels": ["Docker"], "ai_calls": 1}}
    assert service.ats_score_of(ats) == 99
    store = JobStore(str(tmp_path / "j.db"))

    async def run():
        await store.init()
        await store.upsert([job.model_copy(update={"ats": ats, "ats_score": 99})])
        await store.upsert([service.score_posting(ctx, job)])  # yeniden toplama
        return await store.get(job.id)

    got = asyncio.run(run())
    assert got.ats["packet"]["score"] == 99 and got.ats_score == 99


def test_rescore_is_idempotent_and_scores_packets(ctx, tmp_path):
    from app.jobs.rescore import rescore_store

    store = JobStore(str(tmp_path / "r.db"))
    jobs = [JobPosting(source="manual", external_id=k, url="https://example.invalid/" + k, title=t,
                       description=d, ats={"base": {"score": 54}, "tailored": {"score": 54}}, ats_score=54)
            for k, (t, d) in JOBS.items()]
    packets = [{"job_id": jobs[0].id, "status": "ready",
                "cv": _fake_cv(["Java", "Spring Boot", "PostgreSQL", "Docker", "Git", "Kafka"])}]

    async def run():
        await store.init()
        await store.upsert(jobs)
        first = await rescore_store(store, ctx, packets)
        second = await rescore_store(store, ctx, packets)
        return first, second, await store.get(jobs[0].id)

    first, second, j0 = asyncio.run(run())
    assert first["rescored"] == 3 and first["packets_scored"] == 1
    assert second["rescored"] == 0
    assert j0.ats["v"] == service.ATS_VERSION and j0.ats_score == j0.ats["packet"]["score"]
    assert j0.ats["packet"]["score"] > j0.ats["base"]["score"]
