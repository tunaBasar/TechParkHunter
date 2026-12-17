"""Claude Desktop için yerel MCP sunucusu (stdio): `python -m app.mcp.stdio` / `techparkhunter-mcp`.

Aynı araçları (tools.py) kullanıcının yerel veritabanında, tek yerel kullanıcı (id 1) bağlamında
çalıştırır. stdout yalnız MCP protokolüdür; günlükler ve başıboş çıktılar stderr'e gider.
Veri dizini: env DATA_DIR, yoksa uygulamanın varsayılanı (app.config).
"""

from __future__ import annotations

import asyncio
import logging
import sys

log = logging.getLogger("techparkhunter.mcp")
LOCAL_USER_ID = 1


async def _prepare() -> None:
    """Paylaşılan DB, yerel kullanıcı ve şema (idempotent)."""
    from app.platform import tenancy

    tenancy.init_shared()
    try:
        from app.platform import local
    except ImportError:  # yerel kullanıcı modülü yoksa: doğrudan şema kur
        local = None
    if local is not None and hasattr(local, "ensure_local_user"):
        await local.ensure_local_user()
    from pathlib import Path

    from app.api.deps import get_db, get_job_store
    from app.config import settings
    from app.mcp import backups

    Path(settings.DATA_DIR).mkdir(parents=True, exist_ok=True)
    await get_db().init_db()
    await get_job_store().init()
    backups.init_user()
    # Uygulama hiç açılmadan da çalışsın: sağlayıcı/yönlendirme, Arama Profili ve Hayat Belgesi tabloları.
    from app.api.routes import core_ai

    core_ai.init()


async def serve() -> None:
    from app.mcp.tools import build_server
    from app.platform import tenancy

    uid = getattr(_local_module(), "LOCAL_USER_ID", LOCAL_USER_ID)
    with tenancy.use_user(uid):
        await _prepare()
        mcp = build_server()
        log.info("TechPark Hunter MCP (stdio) hazır; kullanıcı %s", uid)
        await mcp.run_stdio_async()


def _local_module():
    try:
        from app.platform import local
        return local
    except ImportError:
        return None


def main() -> None:
    logging.basicConfig(stream=sys.stderr, level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    real_stdout = sys.stdout
    sys.stdout = sys.stderr  # içe aktarma sırasında print'ler protokolü bozmasın
    try:
        import app.config  # noqa: F401
    finally:
        sys.stdout = real_stdout
    try:
        asyncio.run(serve())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
