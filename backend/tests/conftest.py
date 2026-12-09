"""Ortak test düzeni.

Mevcut testler tek kullanıcılı (LEGACY) bağlamda çalışır: eski yollar
(`set_db_path`, `settings.DATA_DIR` monkeypatch'i) aynen geçerlidir ve kimliği
doğrulanan istekler de LEGACY bağlamına düşer. Çok kullanıcılı davranış
`multiuser` fixture'ı ile (tests/test_tenancy.py) gerçek kullanıcı dizinleriyle
denenir.
"""

import pytest

from app.platform import auth, tenancy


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
    if "multiuser" in request.fixturenames:
        tenancy.reset(tok)
        tok = tenancy.set_current(None)
    else:
        auth.set_legacy_requests(True)
    try:
        yield
    finally:
        tenancy.reset(tok)
        auth.set_legacy_requests(False)
        tenancy.set_shared_db_path(None)
