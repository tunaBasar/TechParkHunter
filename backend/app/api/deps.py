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


@lru_cache
def get_brief_service() -> BriefService:
    settings = get_settings()
    return BriefService(data_dir=settings.DATA_DIR)


@lru_cache
def get_email_service() -> EmailService:
    settings = get_settings()
    return EmailService(settings)


@lru_cache
def get_json_store() -> JsonStore:
    settings = get_settings()
    return JsonStore(data_dir=f"{settings.DATA_DIR}/companies")


@lru_cache
def get_db() -> DatabaseManager:
    settings = get_settings()
    return DatabaseManager(db_path=settings.DATABASE_URL)


@lru_cache
def get_job_store() -> JobStore:
    settings = get_settings()
    return JobStore(db_path=settings.DATABASE_URL)
