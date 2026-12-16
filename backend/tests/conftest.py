"""Ortak test düzeni.

Mevcut testler tek kullanıcılı (LEGACY) bağlamda çalışır: eski yollar
(`set_db_path`, `settings.DATA_DIR` monkeypatch'i) aynen geçerlidir ve kimliği
doğrulanan istekler de LEGACY bağlamına düşer. Çok kullanıcılı davranış
`multiuser` fixture'ı ile (tests/test_tenancy.py) gerçek kullanıcı dizinleriyle
denenir.
"""

import pytest

from app.platform import local, tenancy


@pytest.fixture(autouse=True)
def _no_background_scheduler(monkeypatch):
    """TestClient açılışı gerçek Gmail/arama işlerini çalıştırmaz. Zamanlayıcı testleri
    run_due()'yu sahte işlerle doğrudan çağırır. .env'deki gerçek hesaplara dokunulmaz."""
    from app.platform import scheduler

    monkeypatch.setattr(scheduler, "start", lambda: None)


@pytest.fixture(autouse=True)
def _no_real_apply_resolve(monkeypatch):
    """Testlerde başvuru adresi çözümü gerçek siteye gitmez (testler kendi fetch'ini koyar)."""
    from app.jobs import apply_resolve

    monkeypatch.setattr(apply_resolve, "fetch", lambda *a, **k: None)


@pytest.fixture(autouse=True)
def _legacy_tenant(request, tmp_path_factory, monkeypatch):
    from app.config import settings

    tok = tenancy.set_current(tenancy.LEGACY)
    # Gerçek backend/data'ya asla düşülmesin: kök varsayılan olarak geçici dizin.
    monkeypatch.setattr(settings, "DATA_DIR", str(tmp_path_factory.mktemp("root")))
    if {"multiuser", "local_root"} & set(request.fixturenames):
        tenancy.reset(tok)
        tok = tenancy.set_current(None)
    else:
        local.set_legacy_requests(True)
    try:
        yield
    finally:
        tenancy.reset(tok)
        local.set_legacy_requests(False)
        tenancy.set_shared_db_path(None)


@pytest.fixture
def server_linkedin(monkeypatch):
    """Eski düzen: LinkedIn sunucu tarayıcısıyla kontrol edilen site. Sunucu sitelerinin genel
    mekanizmasını (çerez, kontrol, tazeleme, davet) LinkedIn örneğiyle sınayan eski testler için.
    Gerçek yapılandırmada LinkedIn yalnız telefondadır (tests/test_search_plan.py)."""
    from app.live.sites import SITE_BY_NAME

    li = SITE_BY_NAME["linkedin"]
    for k, v in {"check_url": "https://www.linkedin.com/feed/", "server_reachable": True,
                 "phone_collect": False, "check": "server", "store_cookies": True, "note": ""}.items():
        monkeypatch.setitem(li, k, v)
    yield li
