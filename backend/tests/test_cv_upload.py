"""Mevcut CV.pdf yükleme (/api/cv): doğrulama, kullanıcı yalıtımı, ATS temelinin kaynağı.

Sahte kişi Deniz Yılmaz; yapay zeka çağrılmaz.
"""

from __future__ import annotations

import asyncio
import shutil
from pathlib import Path

from app.platform import tenancy
from tests.test_core_ai import _tiny_pdf
from tests.test_tenancy import _h, _two_users, app_client, multiuser  # noqa: F401

EXAMPLE_INV = Path(__file__).parents[1] / "app" / "cv" / "cv_inventory.example.yaml"
CV_TEXT = "Deniz Yilmaz deniz@example.com Skills: Java, Spring Boot, PostgreSQL, Git"
JOB = ("Junior Backend Developer\nRequirements: Java, Spring Boot, PostgreSQL, REST APIs, Docker, Git, "
       "C#, Kafka.\nNice to have: Kubernetes.")


def _pdf_upload(data: bytes, name="Deniz_CV.pdf", ctype="application/pdf"):
    return {"file": (name, data, ctype)}


def _job_ats(uid: int, job_id: str) -> dict:
    from app.jobs.models import JobStore
    from app.platform.db import default_db_path

    async def run():
        with tenancy.use_user(uid):
            store = JobStore(default_db_path())
            await store.init()
            return (await store.get(job_id)).ats

    return asyncio.run(run())


def test_upload_validation(app_client):
    c = app_client
    a, _ = _two_users(c)
    h = _h(a["token"])
    assert c.get("/api/cv", headers=h).json() == {"present": False, "filename": None, "uploaded_at": None,
                                                  "text_chars": 0, "skills": []}
    r = c.post("/api/cv", headers=h, files=_pdf_upload(_tiny_pdf(CV_TEXT), ctype="text/plain"))
    assert r.status_code == 400 and "PDF" in r.json()["detail"]
    r = c.post("/api/cv", headers=h, files=_pdf_upload(b"merhaba dunya"))
    assert r.status_code == 400 and "geçerli" in r.json()["detail"]
    r = c.post("/api/cv", headers=h, files=_pdf_upload(b"%PDF-1.4\n" + b"0" * (5 * 1024 * 1024)))
    assert r.status_code == 400 and "5 MB" in r.json()["detail"]
    r = c.post("/api/cv", headers=h, files=_pdf_upload(_tiny_pdf("")))
    assert r.status_code == 400 and "metin" in r.json()["detail"]
    assert c.get("/api/cv", headers=h).json()["present"] is False
    assert c.get("/api/cv/file", headers=h).status_code == 404
    assert c.delete("/api/cv", headers=h).status_code == 404


def test_upload_isolation_and_base_source(app_client, multiuser):
    c = app_client
    a, b = _two_users(c)
    ha, hb = _h(a["token"]), _h(b["token"])
    uid = a["user"]["id"]
    prof = tenancy.user_dir(uid) / "profile"
    prof.mkdir(parents=True, exist_ok=True)
    shutil.copy(EXAMPLE_INV, prof / "cv_inventory.yaml")
    job = c.post("/api/jobs/manual", headers=ha, json={"text": JOB, "title": "Junior Backend Developer",
                                                        "company": "Acme"}).json()
    before = _job_ats(uid, job["id"])
    assert before["base"]["source"] == "inventory"

    data = _tiny_pdf(CV_TEXT)
    r = c.post("/api/cv", headers=ha, files=_pdf_upload(data, name="../../Deniz_CV.pdf"))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["present"] and body["filename"] == "Deniz_CV.pdf" and body["rescored"] >= 1
    assert body["text_chars"] > 0 and {"Java", "PostgreSQL"} <= set(body["skills"])
    assert (prof / "cv.pdf").read_bytes() == data
    after = _job_ats(uid, job["id"])
    assert after["base"]["source"] == "cv_pdf"
    assert after["base"]["score"] != before["base"]["score"]
    f = c.get("/api/cv/file", headers=ha)
    assert f.status_code == 200 and f.content == data

    # B kullanıcısı A'nın CV'sini görmez
    assert c.get("/api/cv", headers=hb).json()["present"] is False
    assert c.get("/api/cv/file", headers=hb).status_code == 404
    assert not (tenancy.user_dir(b["user"]["id"]) / "profile" / "cv.pdf").exists()

    # yeniden yükleme idempotent: aynı puan
    c.post("/api/cv", headers=ha, files=_pdf_upload(data))
    assert _job_ats(uid, job["id"])["base"]["score"] == after["base"]["score"]

    r = c.delete("/api/cv", headers=ha)
    assert r.status_code == 200 and r.json()["present"] is False and r.json()["rescored"] >= 1
    back = _job_ats(uid, job["id"])
    assert back["base"]["source"] == "inventory" and back["base"]["score"] == before["base"]["score"]
