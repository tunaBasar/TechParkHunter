from functools import lru_cache

from app.ai.service import BriefService
from app.config import Settings
from app.email.service import EmailService
from app.jobs.models import JobStore
from app.storage.db import DatabaseManager
from app.storage.json_store import JsonStore


@lru_cache
def get_settings() -> Settings:
    return Settings()


# Kullanıcıya bağlı nesneler bağlamdaki yola göre önbelleklenir (bkz. platform/tenancy.py).
@lru_cache(maxsize=256)
def _brief_service(data_dir: str) -> BriefService:
    return BriefService(data_dir=data_dir)


def get_brief_service() -> BriefService:
    return _brief_service(get_settings().DATA_DIR)


def get_email_service() -> EmailService:
    from app.platform.tenancy import current_user_id

    settings = get_settings()
    if current_user_id() != 1:
        # .env'deki Gmail bilgisi taşınan ilk hesabındır; diğerleri kendi sırlarını kullanır.
        settings = settings.model_copy(update={"GMAIL_ADDRESS": "", "GMAIL_APP_PASSWORD": ""})
    return EmailService(settings)


@lru_cache(maxsize=256)
def _json_store(path: str) -> JsonStore:
    return JsonStore(data_dir=path)


def get_json_store() -> JsonStore:
    return _json_store(f"{get_settings().DATA_DIR}/companies")


@lru_cache(maxsize=256)
def _db(path: str) -> DatabaseManager:
    return DatabaseManager(db_path=path)


def get_db() -> DatabaseManager:
    return _db(get_settings().DATABASE_URL)


@lru_cache(maxsize=256)
def _job_store(path: str) -> JobStore:
    return JobStore(db_path=path)


def _keep_job_ids() -> set[str]:
    """Başvuru kuyruğundaki (toplu başvuru) ilanlar: kaynağı kapansa da görünür kalır."""
    try:
        from app.platform.db import connect

        with connect() as c:
            return {r[0] for r in c.execute("SELECT job_id FROM apply_batch_items")}
    except Exception:  # noqa: BLE001  tablo yok
        return set()


def _hidden_provider():
    from app.jobs.sources import hidden_job_sources

    srcs = hidden_job_sources(get_settings().DATA_DIR)
    return (srcs, _keep_job_ids() if srcs else set())


def get_job_store() -> JobStore:
    store = _job_store(get_settings().DATABASE_URL)
    store.hidden_provider = _hidden_provider
    return store
