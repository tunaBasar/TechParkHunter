"""Olay döngüsünü bloklayan sqlite3 yazımı, aiosqlite'ın açık işlemiyle kilitlenmesin.

Açık işlem (execute ile commit arası) ancak döngü çalışırsa biter. Senkron yazım döngüyü tutarsa
15 sn "database is locked" olur. Yazımlar iş parçacığında olmalı: döngü commit'i işler.
"""

from __future__ import annotations

import asyncio
import time

import aiosqlite
import pytest

from app.jobs.models import JobPosting, JobStore
from app.platform import db as platform_db


@pytest.fixture
def dbpath(tmp_path):
    platform_db.set_db_path(str(tmp_path / "t.db"))
    yield platform_db.default_db_path()
    platform_db.set_db_path(None)


async def _with_open_txn(path, work):
    async with aiosqlite.connect(path) as db:
        await db.execute("CREATE TABLE IF NOT EXISTS _hold (x)")
        await db.execute("INSERT INTO _hold VALUES (1)")  # yazma kilidi, commit döngüye bağlı

        async def commit_later():
            await asyncio.sleep(0.3)
            await db.commit()

        t0 = time.monotonic()
        await asyncio.gather(work(), commit_later())
        return time.monotonic() - t0


def test_job_upsert_not_blocked_by_open_txn(dbpath):
    async def scenario():
        store = JobStore(dbpath)
        await store.init()
        job = JobPosting(source="manual", external_id="1", url="https://example.invalid/1",
                         title="Backend", company="Örnek", description="x")
        return await _with_open_txn(dbpath, lambda: store.upsert([job])), await store.get(job.id)

    elapsed, got = asyncio.run(scenario())
    assert elapsed < 5 and got is not None


def test_run_activity_and_save_not_blocked_by_open_txn(dbpath):
    from app.platform import activity
    from app.search import runs

    async def scenario():
        runs.init()
        activity.init()

        async def work():
            await runs._arecord("t", "metin")

        return await _with_open_txn(dbpath, work)

    assert asyncio.run(scenario()) < 5
