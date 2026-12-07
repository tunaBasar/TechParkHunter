"""POST /api/jobs/manual mantığı: ağsız (sahte getirici + fixture)."""

import asyncio
from pathlib import Path

import pytest

from app.jobs import manual
from app.jobs.manual import ManualJobError, build_manual_job, detect_site, manual_job_id, normalize_url
from app.jobs.models import JobStore

FX = Path(__file__).parent / "fixtures" / "jobs"


def run(c):
    return asyncio.run(c)


def fetcher(name):
    async def f(url, site):
        return (FX / name).read_text(encoding="utf-8")
    return f


def test_detect_and_normalize():
    assert detect_site("https://tr.linkedin.com/jobs/view/x-4122793734?trk=1") == "linkedin"
    assert detect_site("https://example.test/a") is None
    assert normalize_url("https://tr.linkedin.com/jobs/view/senior-dev-at-x-4122793734?trk=1") == \
        "https://www.linkedin.com/jobs/view/4122793734/"
    assert normalize_url("https://example.test/ilan/?utm=1#x") == "https://example.test/ilan"


def test_text_input_used_directly():
    job = run(build_manual_job(text="Backend Developer\nJava ve Spring bilen biri aranıyor.", company="X"))
    assert job.source == "manual" and job.title == "Backend Developer" and job.company == "X"
    assert job.description.startswith("Backend Developer")


def test_requires_url_or_text_and_valid_url():
    with pytest.raises(ManualJobError):
        run(build_manual_job())
    with pytest.raises(ManualJobError):
        run(build_manual_job(url="ftp://x"))


def test_known_site_uses_site_parser():
    url = "https://tr.linkedin.com/jobs/view/senior-backend-developer-at-jotform-4122793734"
    job = run(build_manual_job(url=url, fetch=fetcher("linkedin_detail.html")))
    assert job.source == "manual" and job.title == "Senior Backend Developer"
    assert job.company == "Jotform" and len(job.description) > 500
    assert job.url == "https://www.linkedin.com/jobs/view/4122793734/"
    assert job.id == manual_job_id(url)  # aynı URL aynı id (tekrar eklemede mevcut döner)


def test_unknown_site_uses_readable_text():
    page = ("<html><head><title>Yazılım Geliştirici - Örnek A.Ş.</title></head><body><nav>Menü Ana Sayfa</nav>"
            "<main><h1>Yazılım Geliştirici</h1><p>" + "Java ve PostgreSQL ile servis geliştirecek ekip arkadaşı arıyoruz. " * 3 +
            "</p></main><footer>Gizlilik</footer></body></html>")

    async def f(url, site):
        return page
    job = run(build_manual_job(url="https://kariyer.ornek.test/ilan/5", fetch=f))
    assert "Menü" not in job.description and "Gizlilik" not in job.description
    assert "PostgreSQL" in job.description and job.title.startswith("Yazılım Geliştirici")


def test_blocked_or_failed_gives_turkish_error():
    async def blocked(url, site):
        return "<title>Access to this page has been denied</title>"
    with pytest.raises(ManualJobError) as e:
        run(build_manual_job(url="https://www.kariyer.net/is-ilani/x-1234567", fetch=blocked))
    assert "yapıştır" in str(e.value)

    async def fail(url, site):
        raise RuntimeError("ağ")
    with pytest.raises(ManualJobError) as e:
        run(build_manual_job(url="https://www.linkedin.com/jobs/view/4122793734/", fetch=fail))
    assert "LinkedIn" in str(e.value)

    async def empty(url, site):
        return "<html><body>kısa</body></html>"
    with pytest.raises(ManualJobError):
        run(build_manual_job(url="https://x.test/a", fetch=empty))


def test_second_add_returns_existing(tmp_path):
    store = JobStore(str(tmp_path / "j.db"))
    run(store.init())
    url = "https://tr.linkedin.com/jobs/view/senior-backend-developer-at-jotform-4122793734"
    job = run(build_manual_job(url=url, fetch=fetcher("linkedin_detail.html")))
    run(store.upsert([job]))
    assert run(store.get(manual_job_id(url))) is not None
    assert manual_job_id(url + "?trk=baska") == job.id
