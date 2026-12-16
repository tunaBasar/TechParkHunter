from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

from app.ai.providers.base import ProviderLimited
from app.config import settings
from app.api.deps import get_db, get_job_store
from app.alerts import routes as alerts_routes
from app.outreach import routes as outreach_routes
from app.campaign import routes as campaign_routes
from app.apply import routes as apply_routes
from app.api.routes import ai, core_ai, jobs, logo as logo_routes, search_plan
from app.mcp import backups as mcp_backups, routes as mcp_routes
from app.platform import setup as platform_setup
from app.utils.logger import get_logger

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("TechPark Hunter API starting...")
    from app.platform import tenancy

    from app.platform import local

    logger.info("Veri dizini: %s", tenancy.root_data_dir())
    tenancy.init_shared()
    campaign_routes.init()

    async def _init_user_tables():
        # Kullanıcı DB şeması (yerelde tek kullanıcı, id 1). İşlerin
        # zamanlayıcı kaydı da bu init'lerde; tekrar kayıt zararsız.
        await get_db().init_db()
        await get_job_store().init()
        core_ai.init()
        await alerts_routes.init()
        outreach_routes.init()
        apply_routes.init()
        platform_setup.init_user()
        mcp_backups.init_user()
        # Konum şartı: kayıtlı değerlendirmelere yapay zekasız geri dönük uygulama (idempotent).
        from app.jobs.location_gate import regate_current_user

        await regate_current_user()
        # ATS biçimi (base/potential/missing/packet): yapay zekasız geri dönük hesap (idempotent).
        from app.jobs.rescore import rescore_current_user

        await rescore_current_user()

    tenancy.register_user_initializer(_init_user_tables)
    if not local._legacy_requests:
        await local.ensure_local_user()
    await tenancy.for_each_user(tenancy.init_user_storage, label="şema")
    logger.info("Database initialized")
    await platform_setup.startup()
    yield
    await apply_routes.shutdown()
    await platform_setup.shutdown()
    from app.serve import clear_runtime
    clear_runtime()
    logger.info("Shutting down...")


app = FastAPI(title="TechPark Hunter API", version="1.0.0", lifespan=lifespan)


@app.exception_handler(ProviderLimited)
async def _provider_limited(_request, exc: ProviderLimited):
    # Kullanım sınırı bağlantı hatası değildir: anlaşılır 409.
    return JSONResponse({"detail": str(exc)}, status_code=409)


platform_setup.install(app)  # yerel bağlam ara katmanı CORS'tan önce eklenmeli (CORS dışta kalır)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.ALLOWED_ORIGINS.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(ai.router, prefix="/api/ai", tags=["ai"])
app.include_router(logo_routes.router, prefix="/api/logo", tags=["logo"])
app.include_router(jobs.router, prefix="/api/jobs", tags=["jobs"])
app.include_router(jobs.ats_router, prefix="/api/ats", tags=["ats"])
from app.cv import upload as cv_upload  # noqa: E402
app.include_router(cv_upload.router, prefix="/api/cv", tags=["cv"])
app.include_router(search_plan.router, prefix="/api/search-plan", tags=["search-plan"])
app.include_router(alerts_routes.router, prefix="/api/alerts", tags=["alerts"])
from app.search import routes as search_routes  # noqa: E402
app.include_router(search_routes.router, prefix="/api/search", tags=["search"])
app.include_router(outreach_routes.router, prefix="/api", tags=["outreach"])
app.include_router(campaign_routes.router, prefix="/api/campaign", tags=["campaign"])
core_ai.include(app)
apply_routes.include(app)
app.include_router(mcp_routes.router, prefix="/api/claude-desktop", tags=["claude-desktop"])


@app.get("/health")
async def health():
    return {"status": "healthy", "app": "techparkhunter"}


from app.platform import webui  # noqa: E402

webui.install(app)  # en sonda: derlenmiş web arayüzü + SPA geri düşüşü
