"""Teknokent YAML yapılandırmaları (ağsız): şema, şehir/remote_only kuralları, API okuyucu."""

import asyncio

import pytest

from app.scraping import engine
from app.scraping.config_loader import SITES_DIR, list_available_sites, load_site_config

SLUGS = sorted(p.stem for p in SITES_DIR.glob("*.yaml") if not p.stem.startswith("_"))


@pytest.mark.parametrize("slug", SLUGS)
def test_every_config_is_valid(slug):
    cfg = load_site_config(slug)
    assert cfg.site.slug == slug
    assert cfg.api or (cfg.selectors and cfg.navigation)
    assert cfg.site.city, "şehir zorunlu (docs/teknokentler.md)"
    if cfg.selectors:
        detail = cfg.selectors.detail_page.fields if cfg.selectors.detail_page else {}
        assert "name" in cfg.selectors.fields or "name" in detail


def test_istanbul_sites_are_remote_only():
    for slug in SLUGS:
        cfg = load_site_config(slug)
        if cfg.site.city == "İstanbul":
            assert cfg.site.remote_only, slug
        else:
            assert not cfg.site.remote_only, slug


def test_required_ankara_sites_present():
    hac = load_site_config("hacettepe_teknokent")
    assert hac.site.city == "Ankara" and "savunma_sanayi_havacilik" in hac.site.company_list_url
    assert hac.selectors.company_container == "div.firma"
    assert "div.firma_detay_bilgi" in hac.selectors.detail_page.fields["contact_email"].selector
    assert load_site_config("ostim_teknopark").site.city == "Ankara"
    assert load_site_config("gazi_teknopark").api is not None
    assert {"hacettepe_teknokent", "ostim_teknopark", "gazi_teknopark"} <= set(SLUGS)


def test_list_available_sites_exposes_city_and_remote_flag():
    sites = {s["slug"]: s for s in list_available_sites()}
    assert sites["hacettepe_teknokent"]["city"] == "Ankara"
    assert sites["yildiz_teknopark"]["remote_only"] is True


def test_no_relevance_prefilter_in_engine():
    import inspect
    assert "is_relevant_company" not in inspect.getsource(engine)


def test_api_site_maps_json_to_companies(monkeypatch):
    payload = {"data": {"unitUi": [
        {"unit": {"name": "Savunma Dostu Ltd.", "description": "www.ornek.test", "description1": "Radar yazılımı",
                  "eposta": "Yok"}},
        {"unit": {"name": "İkinci A.Ş.", "description": None, "description1": "Bulut", "eposta": "mailto:a@b.test"}},
        {"unit": {"name": "", "description": "x"}},
    ]}}

    class Resp:
        def raise_for_status(self): pass
        def json(self): return payload

    class Client:
        def __init__(self, **kw): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def get(self, url): return Resp()

    import httpx
    monkeypatch.setattr(httpx, "AsyncClient", Client)
    data, res = asyncio.run(engine.ScrapingEngine().scrape_site(load_site_config("gazi_teknopark")))
    assert res.status == "completed" and res.total_found == 2
    first = data.companies[0]
    assert first.name == "Savunma Dostu Ltd." and first.website == "www.ornek.test"
    assert first.contact_email is None  # "Yok" temizlenir
    assert data.companies[1].contact_email == "a@b.test"
    assert "savunma" in first.sector_tags or first.description == "Radar yazılımı"
