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
from app.api.routes import ai, companies, core_ai, jobs, logo as logo_routes, scraping, search_plan
from app.assistant import routes as assistant_routes, store as assistant_store
from app.profiles import routes as profiles_routes, store as profiles_store
from app.mcp import routes as mcp_routes, server as mcp_server
from app.platform import setup as platform_setup
from app.utils.logger import get_logger

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("TechPark Hunter API starting...")
    from app.platform import tenancy

    tenancy.init_shared()
    campaign_routes.init()
    pending = tenancy.legacy_layout_pending()
    if pending:
        logger.error(pending)
        raise RuntimeError(pending)

    async def _init_user_tables():
        # Kullanıcı DB şeması (her kullanıcı için, yeni kayıtta da). İşlerin
        # zamanlayıcı kaydı da bu init'lerde; tekrar kayıt zararsız.
        await get_db().init_db()
        await get_job_store().init()
        core_ai.init()
        await alerts_routes.init()
        outreach_routes.init()
        apply_routes.init()
        platform_setup.init_user()
        mcp_server.init_user()
        assistant_store.init()
        profiles_store.init()
        # Konum şartı: kayıtlı değerlendirmelere yapay zekasız geri dönük uygulama (idempotent).
        from app.jobs.location_gate import regate_current_user

        await regate_current_user()

    tenancy.register_user_initializer(_init_user_tables)
    await tenancy.for_each_user(tenancy.init_user_storage, label="şema")
    logger.info("Database initialized")
    await platform_setup.startup()
    await mcp_server.startup(app)
    yield
    await apply_routes.shutdown()
    await mcp_server.shutdown(app)
    await platform_setup.shutdown()
    logger.info("Shutting down...")


app = FastAPI(title="TechPark Hunter API", version="1.0.0", lifespan=lifespan)


@app.exception_handler(ProviderLimited)
async def _provider_limited(_request, exc: ProviderLimited):
    # Kullanım sınırı bağlantı hatası değildir: anlaşılır 409.
    return JSONResponse({"detail": str(exc)}, status_code=409)


platform_setup.install(app)  # auth middleware CORS'tan önce eklenmeli (CORS dışta kalır)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.ALLOWED_ORIGINS.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(companies.router, prefix="/api/companies", tags=["companies"])
app.include_router(scraping.router, prefix="/api/scrape", tags=["scraping"])
app.include_router(ai.router, prefix="/api/ai", tags=["ai"])
app.include_router(logo_routes.router, prefix="/api/logo", tags=["logo"])
app.include_router(jobs.router, prefix="/api/jobs", tags=["jobs"])
app.include_router(jobs.ats_router, prefix="/api/ats", tags=["ats"])
app.include_router(search_plan.router, prefix="/api/search-plan", tags=["search-plan"])
app.include_router(alerts_routes.router, prefix="/api/alerts", tags=["alerts"])
from app.search import routes as search_routes  # noqa: E402
app.include_router(search_routes.router, prefix="/api/search", tags=["search"])
app.include_router(outreach_routes.router, prefix="/api", tags=["outreach"])
app.include_router(campaign_routes.router, prefix="/api/campaign", tags=["campaign"])
core_ai.include(app)
apply_routes.include(app)
app.include_router(assistant_routes.router, prefix="/api/assistant", tags=["assistant"])
app.include_router(profiles_routes.router, prefix="/api/profiles", tags=["profiles"])
app.include_router(mcp_routes.router, prefix="/api/mcp", tags=["mcp"])
mcp_server.include(app)


@app.get("/")
async def root():
    return {"status": "running", "app": "TechPark Hunter"}


@app.get("/health")
async def health():
    return {"status": "healthy"}
