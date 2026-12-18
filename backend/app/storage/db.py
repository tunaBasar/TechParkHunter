import asyncio
import json
from datetime import datetime, timezone
from typing import Optional

import aiosqlite

from app.storage.merge import dedupe_companies
from app.storage.models import CompanyFilter, ScrapedData

CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS companies (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    source TEXT NOT NULL,
    source_name TEXT,
    sector TEXT,
    sector_tags TEXT,
    description TEXT,
    website TEXT,
    contact_email TEXT,
    detail_url TEXT,
    application_status TEXT DEFAULT 'not_applied',
    notes TEXT DEFAULT '',
    scraped_at TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
    website_source TEXT DEFAULT '',
    website_verified INTEGER,
    website_confidence REAL,
    website_reasons TEXT DEFAULT '',
    email_warning TEXT DEFAULT ''
);
"""

# Site doğrulama alanları (app/campaign/verify.py). Eski tablolara ensure_company_columns ekler.
# website_source: list | search | domain_guess | user | '' (bilinmiyor); website_verified NULL = denetlenmedi.
VERIFY_COLUMNS = {
    "website_source": "TEXT DEFAULT ''",
    "website_verified": "INTEGER",
    "website_confidence": "REAL",
    "website_reasons": "TEXT DEFAULT ''",
    "email_warning": "TEXT DEFAULT ''",
}


def ensure_company_columns(conn) -> None:
    """Eksik doğrulama sütunlarını ekler (sqlite3 bağlantısı; tablo yoksa bir şey yapmaz)."""
    have = {r[1] for r in conn.execute("PRAGMA table_info(companies)")}
    if not have:
        return
    for col, decl in VERIFY_COLUMNS.items():
        if col not in have:
            conn.execute(f"ALTER TABLE companies ADD COLUMN {col} {decl}")

# Yeniden scrape'te kullanıcı alanlarını (başvuru durumu, notlar) asla ezme;
# betiklerle bulunmuş web sitesi / e-posta da korunur. Scrape sadece kaynak
# bilgisini günceller, boş gelen alanlar eski değeri silmez.
# Kurallar app/storage/merge.py ile aynıdır (JSON tarafı oradan birleşir).
UPSERT_COMPANY_SQL = """
INSERT INTO companies (
    id, name, source, source_name, sector, sector_tags,
    description, website, contact_email, detail_url,
    application_status, notes, scraped_at, updated_at
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
ON CONFLICT(id) DO UPDATE SET
    name = excluded.name,
    source = excluded.source,
    source_name = COALESCE(NULLIF(excluded.source_name, ''), companies.source_name),
    sector = COALESCE(NULLIF(excluded.sector, ''), companies.sector),
    sector_tags = CASE
        WHEN excluded.sector_tags IS NULL OR excluded.sector_tags = '[]'
        THEN companies.sector_tags ELSE excluded.sector_tags END,
    description = COALESCE(NULLIF(excluded.description, ''), companies.description),
    website = CASE
        WHEN companies.website IS NULL OR TRIM(companies.website) IN ('', '#')
        THEN excluded.website ELSE companies.website END,
    contact_email = COALESCE(NULLIF(TRIM(companies.contact_email), ''), excluded.contact_email),
    detail_url = COALESCE(NULLIF(excluded.detail_url, ''), companies.detail_url),
    scraped_at = excluded.scraped_at,
    updated_at = CURRENT_TIMESTAMP
"""

CREATE_INDEXES_SQL = [
    "CREATE INDEX IF NOT EXISTS idx_source ON companies(source);",
    "CREATE INDEX IF NOT EXISTS idx_sector ON companies(sector);",
    "CREATE INDEX IF NOT EXISTS idx_status ON companies(application_status);",
    "CREATE INDEX IF NOT EXISTS idx_name ON companies(name);",
]


class DatabaseManager:
    def __init__(self, db_path: str = "techpark_hunter.db"):
        self.db_path = db_path

    async def init_db(self):
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(CREATE_TABLE_SQL)
            have = {r[1] for r in await db.execute_fetchall("PRAGMA table_info(companies)")}
            for col, decl in VERIFY_COLUMNS.items():
                if col not in have:
                    await db.execute(f"ALTER TABLE companies ADD COLUMN {col} {decl}")
            for index_sql in CREATE_INDEXES_SQL:
                await db.execute(index_sql)
            await db.commit()

    async def upsert_companies(self, data: ScrapedData):
        """Scrape sonucunu yazar. Yeni şirketleri ekler; var olanlarda sadece
        kaynak bilgisini günceller (bkz. UPSERT_COMPANY_SQL)."""
        rows = [(company.id, company.name, data.source, data.source_name, company.sector,
                 json.dumps(company.sector_tags), company.description, company.website,
                 company.contact_email, company.detail_url, company.application_status.value,
                 company.notes, data.scraped_at.isoformat())
                for company in dedupe_companies(data.companies)]

        def _write() -> None:
            from app.platform.db import open_conn  # kısa tek iş parçacığı işlemi (kilit döngüye bağlı kalmaz)

            conn = open_conn(self.db_path)
            try:
                for row in rows:
                    conn.execute(UPSERT_COMPANY_SQL, row)
                conn.commit()
            finally:
                conn.close()

        await asyncio.to_thread(_write)

    async def get_companies(self, filter: CompanyFilter) -> tuple[list[dict], int]:
        conditions = []
        params: list = []

        if filter.source:
            conditions.append("source = ?")
            params.append(filter.source)
        if filter.sector:
            conditions.append("sector = ?")
            params.append(filter.sector)
        if filter.status:
            conditions.append("application_status = ?")
            params.append(filter.status.value)
        if filter.search:
            conditions.append("(name LIKE ? OR description LIKE ?)")
            like = f"%{filter.search}%"
            params.extend([like, like])

        where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""

        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row

            count_cursor = await db.execute(
                f"SELECT COUNT(*) AS total FROM companies {where_clause}", params
            )
            count_row = await count_cursor.fetchone()
            total = count_row["total"]

            offset = (filter.page - 1) * filter.per_page
            rows_cursor = await db.execute(
                f"SELECT * FROM companies {where_clause} "
                "ORDER BY created_at DESC LIMIT ? OFFSET ?",
                params + [filter.per_page, offset],
            )
            rows = await rows_cursor.fetchall()

            companies = []
            for row in rows:
                company = dict(row)
                company["sector_tags"] = json.loads(company["sector_tags"] or "[]")
                companies.append(company)

            return companies, total

    async def get_company(self, company_id: str) -> Optional[dict]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(
                "SELECT * FROM companies WHERE id = ?", (company_id,)
            )
            row = await cursor.fetchone()
            if not row:
                return None
            company = dict(row)
            company["sector_tags"] = json.loads(company["sector_tags"] or "[]")
            return company

    async def update_company_status(
        self, company_id: str, status: str, notes: str
    ) -> bool:
        async with aiosqlite.connect(self.db_path, timeout=15, isolation_level=None) as db:
            cursor = await db.execute(
                """
                UPDATE companies
                SET application_status = ?, notes = ?, updated_at = ?
                WHERE id = ?
                """,
                (status, notes, datetime.now(timezone.utc).isoformat(), company_id),
            )
            await db.commit()
            return cursor.rowcount > 0

    async def delete_company(self, company_id: str) -> bool:
        async with aiosqlite.connect(self.db_path, timeout=15, isolation_level=None) as db:
            cursor = await db.execute(
                "DELETE FROM companies WHERE id = ?", (company_id,)
            )
            await db.commit()
            return cursor.rowcount > 0

    async def update_contact_email(self, company_id: str, contact_email: str) -> bool:
        return await self.update_fields(company_id, {"contact_email": contact_email})

    async def update_fields(self, company_id: str, fields: dict) -> bool:
        """Şirketin verilen alanlarını günceller. `fields` anahtarları DB
        şemasındaki sütun adlarıyla eşleşmeli (örn. website, contact_email,
        sector, description). Boş `fields` için hiçbir şey yapmaz."""
        if not fields:
            return False

        set_clauses = [f"{key} = ?" for key in fields]
        params = list(fields.values())
        params.append(datetime.now(timezone.utc).isoformat())
        params.append(company_id)

        async with aiosqlite.connect(self.db_path, timeout=15, isolation_level=None) as db:
            cursor = await db.execute(
                f"""
                UPDATE companies
                SET {', '.join(set_clauses)}, updated_at = ?
                WHERE id = ?
                """,
                params,
            )
            await db.commit()
            return cursor.rowcount > 0

    async def get_stats(self) -> dict:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row

            total_cursor = await db.execute("SELECT COUNT(*) AS total FROM companies")
            total_row = await total_cursor.fetchone()
            total_companies = total_row["total"]

            by_source_cursor = await db.execute(
                "SELECT source, COUNT(*) AS count FROM companies GROUP BY source"
            )
            by_source_rows = await by_source_cursor.fetchall()
            by_source = {row["source"]: row["count"] for row in by_source_rows}

            by_status_cursor = await db.execute(
                "SELECT application_status, COUNT(*) AS count FROM companies "
                "GROUP BY application_status"
            )
            by_status_rows = await by_status_cursor.fetchall()
            by_status = {
                row["application_status"]: row["count"] for row in by_status_rows
            }

            return {
                "total_companies": total_companies,
                "by_source": by_source,
                "by_status": by_status,
            }
