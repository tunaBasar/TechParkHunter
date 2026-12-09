"""Yeni kullanıcı tohumu: ana firma listesi + ortak ilan dizini.

Hayat Belgesi, Arama Profili, başvuran bilgileri ve CV envanteri boş başlar;
kişiye özel hiçbir varsayılan kopyalanmaz.
"""

from __future__ import annotations

import logging
import sqlite3

from app.platform import tenancy

log = logging.getLogger(__name__)

COMPANY_COLS = ("id", "name", "source", "source_name", "sector", "sector_tags", "description",
                "website", "contact_email", "detail_url", "scraped_at")


def copy_master_companies(user_db: str) -> int:
    """Ortak listedeki firmaları kullanıcı DB'sine ekler; var olanlara dokunmaz.
    Kullanıcı alanları (başvuru durumu, notlar) varsayılanla başlar."""
    tenancy.init_shared()
    cols = ", ".join(COMPANY_COLS)
    from app.platform.db import open_conn
    conn = open_conn(user_db)
    try:
        conn.execute("ATTACH DATABASE ? AS shared", (tenancy.shared_db_path(),))
        cur = conn.execute(f"INSERT OR IGNORE INTO main.companies ({cols}) "
                           f"SELECT {cols} FROM shared.companies")
        conn.commit()
        n = cur.rowcount
        conn.execute("DETACH DATABASE shared")
        return n
    finally:
        conn.close()


async def copy_shared_jobs() -> int:
    from app.api.deps import get_job_store
    from app.jobs.models import JobPosting

    tenancy.init_shared()
    with tenancy.shared_connect() as c:
        rows = c.execute("SELECT data FROM shared_jobs ORDER BY collected_at DESC LIMIT 2000").fetchall()
    jobs = []
    for r in rows:
        try:
            j = JobPosting.model_validate_json(r["data"])
        except Exception:  # noqa: BLE001
            continue
        # Kullanıcıya ait alanlar sıfırdan başlar.
        jobs.append(j.model_copy(update={"ats": {}, "ats_score": None, "ai_eval": {}, "notes": "",
                                         "status": type(j).model_fields["status"].default}))
    if not jobs:
        return 0
    return await get_job_store().upsert(jobs, seeded=True)


async def seed_new_user() -> dict:
    from app.config import settings

    companies = copy_master_companies(settings.DATABASE_URL)
    try:
        jobs = await copy_shared_jobs()
    except Exception:  # noqa: BLE001
        log.exception("Ortak ilanlar yeni kullanıcıya kopyalanamadı")
        jobs = 0
    return {"companies": companies, "jobs": jobs}


async def distribute_companies(data) -> None:
    """Teknokent taraması (ortak toplayıcı): ana listeye yaz, sonra her kullanıcıya
    mevcut upsert kurallarıyla (kullanıcı alanları korunur) dağıt."""
    from app.api.deps import get_db
    from app.storage.db import DatabaseManager

    tenancy.init_shared()
    await DatabaseManager(tenancy.shared_db_path()).upsert_companies(data)

    async def one():
        await get_db().upsert_companies(data)

    await tenancy.for_each_user(one, label="firma dağıtımı")
