"""Yerel masaüstü: tek kullanıcı (id 1), giriş yok.

Veri yerleşimi sunucudakiyle aynıdır (DATA_DIR/shared.db, DATA_DIR/users/1/...),
böylece sunucu yedeği dosya kopyasıyla taşınır. Her /api isteği kullanıcı 1
bağlamında çalışır. Arka uç yalnız 127.0.0.1'e bağlanır; yine de tarayıcıdaki
başka sitelerin yerel API'ye istek atmaması için Host ve Origin denetlenir.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from urllib.parse import urlsplit

from starlette.requests import Request
from starlette.responses import JSONResponse

from app.platform import tenancy

log = logging.getLogger(__name__)

LOCAL_USER_ID = 1
LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1", "[::1]", "testserver"})
EXTENSION_SCHEMES = ("chrome-extension", "moz-extension", "safari-web-extension")

# Testler: True iken istekler LEGACY bağlamında (eski tek dosya yolları) çalışır.
_legacy_requests = False


def set_legacy_requests(on: bool) -> None:
    global _legacy_requests
    _legacy_requests = on


def context() -> tenancy.UserCtx:
    return tenancy.LEGACY if _legacy_requests else tenancy.UserCtx(LOCAL_USER_ID)


def local_user_exists() -> bool:
    tenancy.init_shared()
    with tenancy.shared_connect() as c:
        return c.execute("SELECT 1 FROM users WHERE id=?", (LOCAL_USER_ID,)).fetchone() is not None


async def ensure_local_user(*, seed: bool = True) -> bool:
    """Kullanıcı 1 satırını, dizinini ve şemasını hazırlar (idempotent).
    Yeni oluşturulduysa True döner (ilk açılışta tohum: ana firma listesi, ortak ilanlar)."""
    created = False
    if not local_user_exists():
        with tenancy.shared_connect() as c:
            c.execute("INSERT OR IGNORE INTO users (id, email, name, password_hash, is_admin, created_at)"
                      " VALUES (?,?,?,?,?,?)",
                      (LOCAL_USER_ID, "local@localhost", "", "", 1, datetime.now(timezone.utc).isoformat()))
        created = True
    with tenancy.use_user(LOCAL_USER_ID):
        await tenancy.init_user_storage()
        if created and seed:
            from app.platform import seed as seed_mod

            try:
                await seed_mod.seed_new_user()
            except Exception:  # noqa: BLE001  tohum isteğe bağlı
                log.exception("İlk açılış tohumu yüklenemedi")
    return created


def _host_ok(host_header: str) -> bool:
    host = (host_header or "").strip().lower()
    if host.startswith("["):
        host = host.split("]")[0] + "]"
    else:
        host = host.rsplit(":", 1)[0] if host.count(":") == 1 else host
    return host in LOCAL_HOSTS


def origin_ok(origin: str | None, allowed: set[str]) -> bool:
    if not origin or origin == "null":
        return origin is None
    if origin in allowed:
        return True
    parts = urlsplit(origin)
    if parts.scheme in EXTENSION_SCHEMES:
        return True
    return parts.scheme in ("http", "https") and _host_ok(parts.netloc)


def install(app, allowed_origins: set[str]) -> None:
    """Tüm /api ve /health isteklerinde yerel kullanıcı bağlamı; Host/Origin denetimi."""

    @app.middleware("http")
    async def _local_mw(request: Request, call_next):
        if not _host_ok(request.headers.get("host", "")):
            # DNS yeniden bağlama saldırısı: yerel API yalnız yerel adla çağrılır.
            return JSONResponse({"detail": "Geçersiz Host."}, status_code=403)
        path = request.url.path
        if not path.startswith("/api/"):
            return await call_next(request)
        origin = request.headers.get("origin")
        if origin is not None and not origin_ok(origin, allowed_origins):
            return JSONResponse({"detail": "Bu kaynaktan erişim yok."}, status_code=403)
        tok = tenancy.set_current(context())
        try:
            return await call_next(request)
        finally:
            tenancy.reset(tok)
