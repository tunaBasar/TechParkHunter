"""main.py'ye tek satırla bağlanan kurulum: tablolar, zamanlayıcı, işler."""

from __future__ import annotations

from fastapi import FastAPI


def install(app: FastAPI) -> None:
    from app.config import settings
    from app.platform import auth
    from app.platform.api import router as api_router

    auth.install_auth(app, required=lambda: settings.AUTH_REQUIRED)
    app.include_router(auth.router, prefix="/api/auth", tags=["auth"])
    app.include_router(auth.admin_router, prefix="/api/admin", tags=["admin"])
    app.include_router(auth.account_router, prefix="/api", tags=["account"])
    app.include_router(api_router, prefix="/api", tags=["platform"])


def init_user() -> None:
    """Bağlamdaki kullanıcının platform tabloları."""
    from app.platform import applications, push

    applications.init()
    push.init()


async def startup() -> None:
    from app.platform import auth, scheduler
    from app.platform.retention import retention_job

    auth.init()
    if not auth.is_initialized():
        auth.get_setup_code()
    # Kullanıcı başına işler (scope="user"): zamanlayıcı her kullanıcının bağlamında çalıştırır.
    scheduler.register_job("cv_retention", retention_job, times=["03:30"])
    from app.platform.backup import backup_job, shared_backup_job
    scheduler.register_job("auto_backup", backup_job, times=["04:00"])
    scheduler.register_job("shared_backup", shared_backup_job, times=["04:10"], scope="shared")

    from app.live.refresh import refresh_job, refresh_times
    scheduler.register_job("session_refresh", refresh_job, times=refresh_times)
    # Arama ve yapay zeka kendiliğinden çalışmaz (günde 3 toplama, 15 dakikalık değerlendirme,
    # otomatik paket kaldırıldı). Gmail alarmları saatte bir YALNIZ deterministik okunur;
    # yapay zeka çağıran tek zamanlanmış iş, kullanıcı `search_schedule` açtıysa arama çalışmasıdır.
    from app.search import runs
    scheduler.register_job("gmail_alerts_capture", runs.gmail_capture_job, interval=3600)
    scheduler.register_job("search_schedule", runs.scheduled_tick, interval=20)
    scheduler.start()


async def shutdown() -> None:
    from app.platform import scheduler
    await scheduler.stop()
