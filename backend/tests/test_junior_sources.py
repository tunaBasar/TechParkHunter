"""Junior kaynakları: Techcareer.net, Toptalent, Anbean Kampüs.

Fikstürler gerçek herkese açık sayfalardan kırpıldı (en çok 3 ilan, kişisel iletişim bilgisi yok).
Ağa çıkılmaz; tarayıcı akışı sahte `run_browser_source` ile denenir.
"""
import asyncio
from pathlib import Path

import pytest

from tests.test_tenancy import app_client, multiuser  # noqa: F401

from app.jobs import search_plan as sp
from app.jobs import sources
from app.jobs.collectors import BROWSER_COLLECTORS, anbeankampus, techcareer, toptalent
from app.jobs.company_domain import company_domain
from app.jobs.models import ApplyType, JobPosting

FX = Path(__file__).parent / "fixtures" / "jobs"
SITES = ("techcareer", "toptalent", "anbeankampus")


def fx(name: str) -> str:
    return (FX / name).read_text(encoding="utf-8")


def test_fixtures_have_no_personal_contacts():
    import re

    for site in SITES:
        for kind in ("list", "detail"):
            text = fx(f"{site}_{kind}.html")
            assert not re.search(r"[\w.+-]+@[\w-]+\.[a-z]{2,}", text), (site, kind)
            assert not re.search(r"(\+90|0)\s?5\d{2}\s?\d{3}\s?\d{2}\s?\d{2}", text), (site, kind)


def test_techcareer_listing_and_detail():
    jobs = techcareer.parse_listing(fx("techcareer_list.html"))
    assert 1 <= len(jobs) <= 3
    j = jobs[0]
    assert j.source == "techcareer" and j.url.startswith("https://www.techcareer.net/jobs/detail/")
    assert j.external_id == j.url.rsplit("/", 1)[-1] and j.title and j.company
    assert j.location and "Yerinde" not in j.location and j.tags  # çalışma şekli etikete ayrılır
    d = techcareer.parse_detail(fx("techcareer_detail.html"), j.model_copy(update={"company": ""}))
    assert len(d.description) > 200 and d.posted_at and d.company
    assert any(t.startswith("son başvuru: ") for t in d.tags)
    # applyLink boş: başvuru Techcareer içinde
    assert d.apply_type == ApplyType.EASY_APPLY and d.apply_url == j.url


def test_techcareer_external_apply_link():
    html = fx("techcareer_detail.html").replace('"applyLink": null', '"applyLink": "https://kariyer.ornek-firma.com/ilan/42"')
    job = JobPosting(source="techcareer", external_id="x-1", url="https://www.techcareer.net/jobs/detail/x-1", title="T")
    d = techcareer.parse_detail(html, job)
    assert d.apply_type == ApplyType.EXTERNAL and d.apply_url == "https://kariyer.ornek-firma.com/ilan/42"


def test_toptalent_listing_and_detail():
    jobs = toptalent.parse_listing(fx("toptalent_list.html"))
    assert 1 <= len(jobs) <= 3
    j = next(x for x in jobs if "levance" in x.external_id)
    assert j.url == "https://toptalent.co/levance-digital-business-development-intern-121812"
    assert j.title == "Business Development (Intern)" and j.company == "Levance Digital"
    assert j.location == "Tüm Türkiye"
    d = toptalent.parse_detail(fx("toptalent_detail.html"), j)
    assert len(d.description) > 200 and d.posted_at.startswith("2026-")  # JSON-LD (ham satır sonlu)
    assert "Staj" in d.tags
    assert d.apply_type == ApplyType.EASY_APPLY and d.apply_url == j.url


def test_anbeankampus_listing_skips_closed_and_detail_external():
    jobs = anbeankampus.parse_listing(fx("anbeankampus_list.html"))
    assert 1 <= len(jobs) <= 3
    ids = [j.external_id for j in jobs]
    assert "fibabanka/fibabanka-fintern-future-talent-program-2026" in ids
    assert not any("bsh" in i for i in ids)  # "Başvurular Tamamlandı" atlanır
    j = jobs[ids.index("fibabanka/fibabanka-fintern-future-talent-program-2026")]
    assert j.company == "Fibabanka" and "Staj" in j.tags
    assert j.url == "https://anbeankampus.co/fibabanka/fibabanka-fintern-future-talent-program-2026/"
    d = anbeankampus.parse_detail(fx("anbeankampus_detail.html"), j.model_copy(update={"company": ""}))
    assert len(d.description) > 100 and d.company == "Fibabanka" and d.remote is True
    # Başvuru program ortağının sayfasında: dış adres
    assert d.apply_type == ApplyType.EXTERNAL and d.apply_url.startswith("https://coderspace.io/")


def test_parsers_tolerate_garbage():
    job = JobPosting(source="x", external_id="1", url="https://example.com/1", title="T")
    for mod in (techcareer, toptalent, anbeankampus):
        assert mod.parse_listing("<html><body>yok</body></html>") == []
        assert mod.parse_detail("<html></html>", job).title == "T"


def test_company_domain_ignores_board_hosts():
    for url in ("https://www.techcareer.net/jobs/detail/x-1", "https://toptalent.co/x-1",
                "https://anbeankampus.co/a/b/", "https://coderspace.io/etkinlikler/x/"):
        assert company_domain("Örnek Firma", url) is None, url
    assert company_domain("Örnek Firma", "https://kariyer.ornek-firma.com/ilan/42") == "kariyer.ornek-firma.com"


def test_build_urls_and_levels_from_plan():
    assert techcareer.build_url({}, "stajyer", "", 0) == "https://www.techcareer.net/jobs/stajyer"
    assert techcareer.build_url({}, "deneyimsiz", "", 1).endswith("/jobs/deneyimsiz?jobs%5Bpage%5D=1")
    assert toptalent.build_url({}, "staj-ilanlari", "", 0) == "https://toptalent.co/is-ilanlari/staj-ilanlari"
    assert anbeankampus.build_url({}, "yazılım", "", 1) == "https://anbeankampus.co/ilanlar/?search=yaz%C4%B1l%C4%B1m&page=2"
    assert anbeankampus.build_url({}, anbeankampus.ALL, "", 0) == "https://anbeankampus.co/ilanlar/"

    seen: dict = {}

    async def fake_run(src, cfg, spec):
        seen[spec.site] = src["queries"]
        return []

    import app.jobs.collectors.techcareer as tc
    import app.jobs.collectors.toptalent as tt
    mp = pytest.MonkeyPatch()
    mp.setattr(tc, "run_browser_source", fake_run)
    mp.setattr(tt, "run_browser_source", fake_run)
    try:
        asyncio.run(tc.collect({"levels": ["intern"]}, {}))
        asyncio.run(tt.collect({"levels": ["entry", "junior"]}, {}))
        assert seen == {"techcareer": ["stajyer"], "toptalent": ["yeni-mezun-is-ilanlari"]}
        asyncio.run(tc.collect({"levels": []}, {}))  # seviye yok: tüm junior listeleri
        assert seen["techcareer"] == ["stajyer", "deneyimsiz"]
    finally:
        mp.undo()


def test_sources_registered_and_disabled_by_default(tmp_path):
    by_id = {s["id"]: s for s in sources.DEFAULT_SOURCES["sources"]}
    for site in SITES:
        assert by_id[site]["enabled"] is False and by_id[site]["type"] == site
        assert site in BROWSER_COLLECTORS and site in sources.COLLECTORS
    # Var olan kullanıcı dosyasına da kapalı olarak eklenir.
    path = sources.sources_path(str(tmp_path))
    path.parent.mkdir(parents=True)
    path.write_text("sources:\n- {id: remoteok, type: remoteok, name: RemoteOK, enabled: true}\n", encoding="utf-8")
    loaded = {s["id"]: s for s in sources.load_sources(str(tmp_path))["sources"]}
    assert all(loaded[s]["enabled"] is False for s in SITES)


def test_suggested_sources_follow_plan_levels():
    assert sp.suggested_sources({"levels": ["intern"]}) == ["techcareer", "toptalent", "anbeankampus"]
    assert sp.suggested_sources({"levels": ["junior"]}) == ["techcareer", "toptalent"]
    assert sp.suggested_sources({"levels": []}) == []


def test_suggest_returns_suggested_sources(monkeypatch):
    saved = {}
    monkeypatch.setattr(sp, "save_plan", lambda data, source: saved.setdefault("p", {**data, "source": source}))
    import app.ai.search_profile as profile
    monkeypatch.setattr(profile, "get_profile", lambda: {"text": "Deniz Yılmaz. Yeni mezun yazılımcı."})

    async def fake_task(*args, **kwargs):
        return {"keywords": ["yazılım"], "places": [], "levels": ["entry"], "posted_within_days": 7}

    out = asyncio.run(sp.suggest(run_task=fake_task))
    assert out["suggested_sources"] == ["techcareer", "toptalent", "anbeankampus"]
    assert "suggested_sources" not in saved["p"]  # kaydedilen plana yazılmaz


# --- Elle ekleme, paylaşılan bağlantı ve /api/jobs/lookup ---

MANUAL_CASES = [
    ("techcareer", "https://www.techcareer.net/jobs/detail/it-support-specialist-4614249?utm_source=x",
     "https://www.techcareer.net/jobs/detail/it-support-specialist-4614249", "IT Support Specialist"),
    ("toptalent", "https://toptalent.co/levance-digital-business-development-intern-121812/",
     "https://toptalent.co/levance-digital-business-development-intern-121812", "Business Development (Intern)"),
    ("anbeankampus", "https://anbeankampus.co/fibabanka/fibabanka-fintern-future-talent-program-2026",
     "https://anbeankampus.co/fibabanka/fibabanka-fintern-future-talent-program-2026/",
     "Fibabanka Fintern Future Talent Program 2026"),
]


def test_canonical_and_detect_site():
    from app.alerts.parser import canonical
    from app.jobs import manual

    for site, url, norm, _ in MANUAL_CASES:
        assert manual.detect_site(url) == site
        assert manual.normalize_url(url) == norm
        assert canonical(site, url)[1] == norm
    # ilan olmayan sayfalar
    assert canonical("techcareer", "https://www.techcareer.net/jobs/stajyer") is None
    assert canonical("toptalent", "https://toptalent.co/is-ilanlari/staj-ilanlari") is None
    assert canonical("anbeankampus", "https://anbeankampus.co/blog/cv-nasil-yazilir/") is None
    assert canonical("anbeankampus", "https://anbeankampus.co/ilanlar/") is None


def test_manual_add_uses_site_parser_single_fetch():
    from app.jobs import manual

    for site, url, norm, title in MANUAL_CASES:
        calls = []

        async def fetch(u, s, _site=site):
            calls.append((u, s))
            return fx(f"{_site}_detail.html")

        job = asyncio.run(manual.build_manual_job(url=url, fetch=fetch))
        assert calls == [(url, site)], site  # tek istek
        assert job.source == "manual" and job.url == norm and job.title == title, site
        assert len(job.description) > 100 and f"kaynak:{site}" in job.tags
        if site == "anbeankampus":
            assert job.apply_type == ApplyType.EXTERNAL and job.apply_url.startswith("https://coderspace.io/")
        else:
            assert job.apply_type == ApplyType.EASY_APPLY and job.apply_url == norm


def test_shared_link_uses_site_parser():
    from app.jobs import save_url

    for site, url, norm, title in MANUAL_CASES:
        async def fetch(u, _site=site):
            return fx(f"{_site}_detail.html")

        job = asyncio.run(save_url.build_shared_job(url, fetch=fetch))
        assert job.source == "shared" and job.url == norm and job.title == title, site
        assert len(job.description) > 100 and f"kaynak:{site}" in job.tags


def test_lookup_matches_junior_site_links(app_client):
    from tests.test_tenancy import _h, _two_users

    c = app_client
    a, _ = _two_users(c)
    ha = _h(a["token"])
    url = "https://toptalent.co/levance-digital-business-development-intern-121812"
    r = c.post("/api/jobs/manual", headers=ha, json={"url": url, "text": "Business Development (Intern) ilanı. " * 5,
                                                      "title": "Business Development (Intern)"})
    assert r.status_code in (200, 201), r.text
    jid = r.json()["id"]
    for variant in (url + "/", url + "?utm_source=paylas", url.replace("https://", "http://")):
        assert c.get("/api/jobs/lookup", params={"url": variant}, headers=ha).json() == {"job_id": jid}, variant
