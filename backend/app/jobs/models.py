"""İş ilanı modeli ve SQLite deposu (aynı techpark_hunter.db içinde)."""

from __future__ import annotations

import hashlib
import asyncio
import json
from datetime import datetime, timezone
from enum import Enum
from typing import Optional

import aiosqlite
from pydantic import BaseModel, Field


class JobStatus(str, Enum):
    NEW = "new"                    # toplandı, puanlandı
    SHORTLISTED = "shortlisted"    # başvurmaya değer (kullanıcı ya da Claude)
    PACKET_READY = "packet_ready"  # ilana özel CV + cevaplar hazır
    APPLIED = "applied"            # kullanıcı Başvur'a bastı
    SKIPPED = "skipped"            # ilgilenmiyorum / elendi
    INTERVIEW = "interview"
    REJECTED = "rejected"


class ApplyType(str, Enum):
    EASY_APPLY = "easy_apply"  # site içi form (LinkedIn Easy Apply, Kariyer.net...)
    EXTERNAL = "external"      # şirketin kendi ATS'i (Greenhouse, Lever, Workday...)
    EMAIL = "email"
    UNKNOWN = "unknown"


class JobPosting(BaseModel):
    id: str = ""
    source: str
    external_id: str
    url: str
    title: str
    company: str = ""
    location: str = ""
    remote: Optional[bool] = None
    description: str = ""
    apply_url: str = ""
    apply_url_source: str = ""  # "", page, board_match, text_link
    apply_type: ApplyType = ApplyType.UNKNOWN
    posted_at: Optional[str] = None
    collected_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    tags: list[str] = []
    salary: str = ""
    status: JobStatus = JobStatus.NEW
    ats_score: Optional[int] = None
    ats: dict = {}
    ai_eval: dict = {}
    notes: str = ""

    def model_post_init(self, __context) -> None:
        if not self.id:
            digest = hashlib.sha1(f"{self.source}:{self.external_id}".encode()).hexdigest()[:12]
            self.id = f"{self.source}_{digest}"


CREATE_JOBS_SQL = """
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    external_id TEXT NOT NULL,
    url TEXT NOT NULL,
    title TEXT NOT NULL,
    company TEXT,
    location TEXT,
    remote INTEGER,
    description TEXT,
    apply_url TEXT,
    apply_url_source TEXT DEFAULT '',
    apply_type TEXT,
    posted_at TEXT,
    collected_at TEXT,
    tags TEXT,
    salary TEXT,
    status TEXT DEFAULT 'new',
    ats_score INTEGER,
    ats TEXT,
    ai_eval TEXT,
    notes TEXT DEFAULT '',
    updated_at TEXT
);
"""
CREATE_JOBS_INDEXES = [
    "CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);",
    "CREATE INDEX IF NOT EXISTS idx_jobs_score ON jobs(ats_score);",
    "CREATE INDEX IF NOT EXISTS idx_jobs_source ON jobs(source);",
]

# Yeniden toplamada kullanıcı/Claude alanları (status, notes, ai_eval) korunur.
UPSERT_JOB_SQL = """
INSERT INTO jobs (id, source, external_id, url, title, company, location, remote,
    description, apply_url, apply_url_source, apply_type, posted_at, collected_at, tags, salary,
    status, ats_score, ats, ai_eval, notes, updated_at)
VALUES (:id, :source, :external_id, :url, :title, :company, :location, :remote,
    :description, :apply_url, :apply_url_source, :apply_type, :posted_at, :collected_at, :tags, :salary,
    :status, :ats_score, :ats, :ai_eval, :notes, :updated_at)
ON CONFLICT(id) DO UPDATE SET
    url = excluded.url, title = excluded.title, company = excluded.company,
    location = excluded.location, remote = excluded.remote,
    description = CASE WHEN length(excluded.description) > length(COALESCE(jobs.description, ''))
                       THEN excluded.description ELSE jobs.description END,
    apply_url = CASE WHEN COALESCE(jobs.apply_url_source, '') != '' AND COALESCE(excluded.apply_url_source, '') = ''
                     THEN jobs.apply_url ELSE COALESCE(NULLIF(excluded.apply_url, ''), jobs.apply_url) END,
    apply_url_source = CASE WHEN COALESCE(excluded.apply_url_source, '') != '' THEN excluded.apply_url_source
                            WHEN COALESCE(jobs.apply_url_source, '') != '' THEN jobs.apply_url_source
                            ELSE '' END,
    apply_type = CASE WHEN excluded.apply_type = 'unknown' THEN jobs.apply_type ELSE excluded.apply_type END,
    posted_at = COALESCE(excluded.posted_at, jobs.posted_at),
    tags = excluded.tags, salary = COALESCE(NULLIF(excluded.salary, ''), jobs.salary),
    ats_score = CASE WHEN json_extract(jobs.ats, '$.packet.score') IS NOT NULL
                          AND json_extract(excluded.ats, '$.packet') IS NULL
                     THEN json_extract(jobs.ats, '$.packet.score') ELSE excluded.ats_score END,
    ats = CASE WHEN json_extract(jobs.ats, '$.packet') IS NOT NULL
                    AND json_extract(excluded.ats, '$.packet') IS NULL
                    AND json_valid(excluded.ats) AND json_type(excluded.ats) = 'object'
               THEN json_set(excluded.ats, '$.packet', json(json_extract(jobs.ats, '$.packet')))
               ELSE excluded.ats END,
    updated_at = excluded.updated_at
"""


# Uyum sırası (sort=fit): yapay zeka puanlı ilanlar puan azalan, sonra değerlendirilmemişler
# (ATS puanı, tarih), en sonda ön süzgeç kayıtları (by=prefilter ya da eski biçim).
_PREFILTER_SQL = (
    "(json_extract(ai_eval, '$.by') = 'prefilter' OR json_extract(ai_eval, '$.prefilter') = 1 "
    "OR (json_extract(ai_eval, '$.by') IS NULL AND json_extract(ai_eval, '$.decision') = 'skip' "
    "AND COALESCE(json_extract(ai_eval, '$.score'), 0) = 0 "
    "AND (COALESCE(json_extract(ai_eval, '$.reason'), json_extract(ai_eval, '$.reasons[0]'), '') "
    "LIKE 'Bölge kısıtı%')))")
FIT_ORDER = (
    f"CASE WHEN {_PREFILTER_SQL} THEN 2 "
    "WHEN json_extract(ai_eval, '$.decision') IS NOT NULL THEN 0 ELSE 1 END, "
    "json_extract(ai_eval, '$.score') DESC NULLS LAST, ats_score DESC NULLS LAST, collected_at DESC")


def _row_to_job(row: aiosqlite.Row) -> JobPosting:
    d = dict(row)
    d["tags"] = json.loads(d.get("tags") or "[]")
    d["ats"] = json.loads(d.get("ats") or "{}")
    d["ai_eval"] = json.loads(d.get("ai_eval") or "{}")
    d["remote"] = None if d.get("remote") is None else bool(d["remote"])
    d.pop("updated_at", None)
    return JobPosting(**{k: v for k, v in d.items() if v is not None or k in ("remote", "ats_score")})


SEED_MARK = "seed"
# Kaynağı kapalı olsa da gizlenmeyen durumlar (başvurulmuş / kullanıcının tuttuğu ilanlar).
KEEP_STATUSES = ("applied", "shortlisted", "packet_ready", "interview", "rejected")


class JobStore:
    # Kapalı kaynak süzgeci: (kapalı `source` değerleri, korunacak ilan kimlikleri) döndüren işlev.
    # deps.get_job_store atar; tek başına kurulan depoda yoktur, süzme yapılmaz.
    hidden_provider = None

    def __init__(self, db_path: str):
        self.db_path = db_path

    def hidden_clause(self, hide: bool = True) -> tuple[str, list]:
        """Kapalı kaynak ilanlarını eleyen SQL parçası (başında AND yok). Başvurulmuş/kaydedilmiş
        durumdaki ve kuyruktaki ilanlar elenmez. Eleme yoksa ("", [])."""
        if not hide or self.hidden_provider is None:
            return "", []
        try:
            sources, keep = self.hidden_provider()
        except Exception:  # noqa: BLE001  süzgeç kurulamazsa ilan gizlenmez
            return "", []
        if not sources:
            return "", []
        marks = ",".join("?" * len(sources))
        kept = ",".join(f"'{s}'" for s in KEEP_STATUSES)
        sql = f"NOT (source IN ({marks}) AND COALESCE(status, 'new') NOT IN ({kept})"
        params: list = sorted(sources)
        if keep:
            sql += f" AND id NOT IN ({','.join('?' * len(keep))})"
            params += sorted(keep)
        return sql + ")", params

    def is_hidden(self, job: "JobPosting", _cache: tuple | None = None) -> bool:
        """Python tarafı aynı kural (bellekteki listeleri süzmek için)."""
        if self.hidden_provider is None:
            return False
        try:
            sources, keep = _cache or self.hidden_provider()
        except Exception:  # noqa: BLE001
            return False
        return (job.source in sources and job.status.value not in KEEP_STATUSES
                and job.id not in keep)

    def drop_hidden(self, jobs: list["JobPosting"]) -> list["JobPosting"]:
        if self.hidden_provider is None:
            return jobs
        try:
            cache = self.hidden_provider()
        except Exception:  # noqa: BLE001
            return jobs
        return [j for j in jobs if not self.is_hidden(j, cache)]

    async def init(self) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(CREATE_JOBS_SQL)
            cols = {r[1] for r in await (await db.execute("PRAGMA table_info(jobs)")).fetchall()}
            if "apply_url_source" not in cols:
                await db.execute("ALTER TABLE jobs ADD COLUMN apply_url_source TEXT DEFAULT ''")
            for sql in CREATE_JOBS_INDEXES:
                await db.execute(sql)
            await db.commit()

    async def upsert(self, jobs: list[JobPosting], seeded: bool = False) -> int:
        """Yeni ilan sayısını döner. `seeded`: ortak dizinden tohumlanan satırlar `updated_at='seed'`
        işaretlenir; kullanıcının kendi toplaması bunları ilk kez görünce yeni sayar."""
        now = SEED_MARK if seeded else datetime.now(timezone.utc).isoformat()
        rows = []
        for job in jobs:
            params = job.model_dump(mode="json")
            params.update({
                "tags": json.dumps(job.tags, ensure_ascii=False),
                "ats": json.dumps(job.ats, ensure_ascii=False),
                "ai_eval": json.dumps(job.ai_eval, ensure_ascii=False),
                "remote": None if job.remote is None else int(job.remote),
                "updated_at": now,
            })
            rows.append((job.id, params))

        def _write() -> int:
            # Tek iş parçacığında kısa işlem: aiosqlite'ın await boşluklarında yazma kilidi tutulmaz
            from app.platform.db import open_conn

            conn = open_conn(self.db_path)
            try:
                existing = {r[0] for r in conn.execute(
                    "SELECT id FROM jobs WHERE COALESCE(updated_at,'') != ?", (SEED_MARK,))}
                new = 0
                for jid, params in rows:
                    new += jid not in existing
                    conn.execute(UPSERT_JOB_SQL, params)
                conn.commit()
                return new
            finally:
                conn.close()

        return await asyncio.to_thread(_write)

    async def get(self, job_id: str) -> Optional[JobPosting]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute("SELECT * FROM jobs WHERE id = ?", (job_id,))
            row = await cur.fetchone()
            return _row_to_job(row) if row else None

    async def list(
        self,
        status: Optional[str] = None,
        source: Optional[str] = None,
        min_score: Optional[int] = None,
        search: Optional[str] = None,
        hide_knocked_out: bool = False,  # eski parametre; eleme kaldırıldı, yok sayılır
        limit: int = 200,
        offset: int = 0,
        decision: Optional[str] = None,
        sort: Optional[str] = None,
        include_hidden: bool = False,
    ) -> tuple[list[JobPosting], int]:
        where, params = [], []
        if status:
            where.append("status = ?")
            params.append(status)
        if source:
            where.append("source = ?")
            params.append(source)
        if min_score is not None:
            where.append("ats_score >= ?")
            params.append(min_score)
        if search:
            where.append("(title LIKE ? OR company LIKE ? OR description LIKE ?)")
            params += [f"%{search}%"] * 3
        if decision:
            # Yapay zeka kararı (apply/maybe/skip); Arama Profiline göre verilir.
            where.append("json_extract(ai_eval, '$.decision') = ?")
            params.append(decision)
        hsql, hparams = self.hidden_clause(not include_hidden)
        if hsql:
            where.append(hsql)
            params += hparams
        clause = f"WHERE {' AND '.join(where)}" if where else ""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(f"SELECT COUNT(*) FROM jobs {clause}", params)
            total = (await cur.fetchone())[0]
            order = FIT_ORDER if sort == "fit" else "ats_score DESC NULLS LAST, collected_at DESC"
            cur = await db.execute(
                f"SELECT * FROM jobs {clause} ORDER BY {order} LIMIT ? OFFSET ?",
                params + [limit, offset])
            return [_row_to_job(r) for r in await cur.fetchall()], total

    async def known_external_ids(self, sources: list[str], since: str, limit: int = 500) -> list[str]:
        """`sources` kaynaklarından `since` (ISO) sonrası ilk kez kaydedilen ilanların
        external_id'leri, yeni önce, tekrarsız, en çok `limit`."""
        if not sources:
            return []
        marks = ",".join("?" * len(sources))
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute(
                f"SELECT external_id FROM jobs WHERE source IN ({marks}) AND collected_at >= ? "
                "GROUP BY external_id ORDER BY MAX(collected_at) DESC LIMIT ?",
                [*sources, since, limit])
            return [r[0] for r in await cur.fetchall()]

    async def list_outdated_evals(self, version: int) -> list[JobPosting]:
        """Kararı olan ama `version` sürümüyle puanlanmamış, açık (skipped/applied değil) ilanlar;
        önceki puan azalan. Ön süzgeç süzmesi çağıranda (is_prefilter_eval)."""
        hsql, hparams = self.hidden_clause()
        extra = f"AND {hsql} " if hsql else ""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(
                "SELECT * FROM jobs WHERE json_extract(ai_eval, '$.decision') IS NOT NULL "
                "AND COALESCE(json_extract(ai_eval, '$.score_version'), 0) != ? "
                "AND COALESCE(json_extract(ai_eval, '$.by'), '') != 'prefilter' "
                "AND COALESCE(status, 'new') NOT IN ('skipped', 'applied') " + extra +
                "ORDER BY json_extract(ai_eval, '$.score') DESC NULLS LAST, ats_score DESC NULLS LAST, "
                "collected_at DESC", (version, *hparams))
            return [_row_to_job(r) for r in await cur.fetchall()]

    async def update(self, job_id: str, fields: dict) -> bool:
        allowed = {"status", "notes", "ai_eval", "ats", "ats_score", "apply_type", "apply_url", "apply_url_source",
                   "description", "title", "company", "location"}
        unknown = set(fields) - allowed
        if unknown:
            raise ValueError(f"Güncellenemez alan(lar): {sorted(unknown)}")
        values = {k: (json.dumps(v, ensure_ascii=False) if k in ("ai_eval", "ats") else
                      getattr(v, "value", v)) for k, v in fields.items()}
        values["updated_at"] = datetime.now(timezone.utc).isoformat()
        sets = ", ".join(f"{k} = ?" for k in values)
        # autocommit: execute ile commit arasında await boşluğu kalmaz, kilit döngüye bağlı tutulmaz
        async with aiosqlite.connect(self.db_path, timeout=15, isolation_level=None) as db:
            cur = await db.execute(f"UPDATE jobs SET {sets} WHERE id = ?", [*values.values(), job_id])
            await db.commit()
            return cur.rowcount > 0
