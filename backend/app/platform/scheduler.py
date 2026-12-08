"""Süreç içi asyncio zamanlayıcı. register_job(name, coro_fn, times=|interval=, scope=).

scope="user" (varsayılan): iş her kullanıcı için ayrı bağlamda çalışır; `times`
çağrılabilirse (kullanıcı ayarı) kullanıcı başına değerlendirilir. Bir
kullanıcının hatası diğerlerini durdurmaz.
scope="shared": iş bir kez, bağlamsız çalışır (yalnız ortak veriye dokunmalı).
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Awaitable, Callable, Union

log = logging.getLogger(__name__)
Times = Union[list[str], Callable[[], list[str]]]


@dataclass
class Job:
    name: str
    func: Callable[[], Awaitable]
    times: Times | None = None
    interval: float | None = None
    last_key: str = ""
    last_mono: float = 0.0
    scope: str = "user"
    user_keys: dict = field(default_factory=dict)


_jobs: dict[str, Job] = {}
_task: asyncio.Task | None = None


def register_job(name: str, coro_fn: Callable[[], Awaitable], times: Times | None = None,
                 interval: float | None = None, scope: str = "user") -> None:
    """times: ["08:30", ...] ya da bunları dönen çağrılabilir (ayardan dinamik).
    interval: saniye. Aynı ada tekrar kayıt eskisini değiştirir."""
    if (times is None) == (interval is None):
        raise ValueError("times ya da interval'den tam biri verilmeli")
    if scope not in ("user", "shared"):
        raise ValueError("scope user ya da shared olmalı")
    _jobs[name] = Job(name, coro_fn, times, interval, last_mono=time.monotonic(), scope=scope)


def jobs() -> list[str]:
    return list(_jobs)


def _times_due(job: Job, now: datetime, store: dict, key_name) -> bool:
    times = job.times() if callable(job.times) else job.times
    hhmm = now.strftime("%H:%M")
    key = f"{now.date()} {hhmm}"
    if hhmm in (times or []) and store.get(key_name) != key:
        store[key_name] = key
        return True
    return False


async def _run_for_users(job: Job, now: datetime, interval_due: bool) -> bool:
    from app.platform import tenancy

    ran = False
    for uid in tenancy.user_ids():
        with tenancy.use_user(uid):
            try:
                due = interval_due if job.times is None else _times_due(job, now, job.user_keys, uid)
                if not due:
                    continue
                ran = True
                await job.func()
            except Exception:
                log.exception("Zamanlanmış iş hata verdi: %s (kullanıcı %s)", job.name, uid)
    return ran


async def run_due(now: datetime | None = None, mono: float | None = None) -> list[str]:
    from app.platform import tenancy

    now = now or datetime.now()
    mono = time.monotonic() if mono is None else mono
    ran = []
    for job in list(_jobs.values()):
        interval_due = False
        if job.times is None and mono - job.last_mono >= job.interval:
            job.last_mono = mono
            interval_due = True
        ctx = tenancy.current_or_none()
        if job.scope == "user" and (ctx is None or not ctx.legacy):
            if job.times is None and not interval_due:
                continue
            if await _run_for_users(job, now, interval_due):
                ran.append(job.name)
            continue
        # Ortak iş (ya da testlerin LEGACY bağlamı): bir kez çalışır.
        if job.times is not None:
            try:
                due = _times_due(job, now, job.__dict__, "last_key")
            except Exception:
                log.exception("Zamanlanmış iş saatleri okunamadı: %s", job.name)
                continue
        else:
            due = interval_due
        if due:
            ran.append(job.name)
            try:
                await job.func()
            except Exception:
                log.exception("Zamanlanmış iş hata verdi: %s", job.name)
    return ran


async def _loop():
    while True:
        await run_due()
        await asyncio.sleep(20)


def start() -> None:
    global _task
    if _task is None or _task.done():
        _task = asyncio.create_task(_loop())


async def stop() -> None:
    global _task
    if _task:
        _task.cancel()
        try:
            await _task
        except asyncio.CancelledError:
            pass
        _task = None
