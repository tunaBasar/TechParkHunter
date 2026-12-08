"""main.py'ye tek satırla bağlanan kurulum: tablolar, zamanlayıcı, işler."""

from __future__ import annotations

from fastapi import FastAPI


def install(app: FastAPI) -> None:
    from app.config import settings
    from app.platform import auth
    from app.platform.api import router as api_router

    auth.install_auth(app, required=lambda: settings.AUTH_REQUIRED)
    app.include_router(auth.router, prefix="/api/auth", tags=["auth"])
    app.include_router(api_router, prefix="/api", tags=["platform"])


async def startup() -> None:
    from app.platform import applications, auth, push, scheduler
    from app.platform.retention import retention_job
    from app.platform.settings import get_setting

    auth.init()
    if not auth.is_initialized():
        auth.get_setup_code()
    applications.init()
    push.init()
    scheduler.register_job("cv_retention", retention_job, times=["03:30"])
    from app.platform.backup import backup_job
    scheduler.register_job("auto_backup", backup_job, times=["04:00"])

    async def collect():
        from app.api.deps import get_job_store, get_settings
        from app.jobs.service import collect_and_score
        s = get_settings()
        await collect_and_score(s.DATA_DIR, s.CV_INVENTORY_PATH, get_job_store())

    scheduler.register_job("collect_jobs", collect, times=lambda: get_setting("collect_times"))
    scheduler.start()


async def shutdown() -> None:
    from app.platform import scheduler
    await scheduler.stop()
