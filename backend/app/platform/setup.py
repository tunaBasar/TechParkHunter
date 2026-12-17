"""main.py'ye tek satırla bağlanan kurulum: yerel bağlam, tablolar, zamanlayıcı, işler."""

from __future__ import annotations

from fastapi import FastAPI


def install(app: FastAPI) -> None:
    from app.config import settings
    from app.platform import local
    from app.platform.api import router as api_router

    allowed = {o.strip() for o in settings.ALLOWED_ORIGINS.split(",") if o.strip()}
    local.install(app, allowed)
    app.include_router(api_router, prefix="/api", tags=["platform"])


def init_user() -> None:
    """Bağlamdaki kullanıcının platform tabloları."""
    from app.platform import applications, notifications, scheduler

    applications.init()
    notifications.init()
    scheduler.init_state()


async def startup() -> None:
    from app.platform import scheduler
    from app.platform.retention import retention_job

    # Uygulama yalnız açıkken çalışır: saatli işler kaçırıldıysa açılışta bir kez yetişir,
    # aralıklı işler son çalışma zamanından devam eder (bkz. scheduler.py).
    scheduler.register_job("cv_retention", retention_job, times=["03:30"], catch_up=True)
    from app.platform.backup import backup_job, shared_backup_job
    scheduler.register_job("auto_backup", backup_job, times=["04:00"], catch_up=True)
    scheduler.register_job("shared_backup", shared_backup_job, times=["04:10"], scope="shared")

    # Arama ve yapay zeka kendiliğinden çalışmaz. Gmail alarmları saatte bir YALNIZ deterministik
    # okunur; yapay zeka çağıran tek zamanlanmış iş, kullanıcı `search_schedule` açtıysa aramadır.
    from app.search import runs
    scheduler.register_job("gmail_alerts_capture", runs.gmail_capture_job, interval=3600)
    scheduler.register_job("search_schedule", runs.scheduled_tick, interval=20, persist=False)
    # Ayarda "Yeni taslakları otomatik humanize et" açıksa (varsayılan kapalı).
    from app.ai import humanize
    scheduler.register_job("humanize_auto", humanize.auto_job, interval=120, persist=False)
    scheduler.start()


async def shutdown() -> None:
    from app.platform import scheduler
    await scheduler.stop()
