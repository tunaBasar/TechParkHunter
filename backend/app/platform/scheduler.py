"""Süreç içi asyncio zamanlayıcı. register_job(name, coro_fn, times=|interval=)."""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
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


_jobs: dict[str, Job] = {}
_task: asyncio.Task | None = None


def register_job(name: str, coro_fn: Callable[[], Awaitable], times: Times | None = None,
                 interval: float | None = None) -> None:
    """times: ["08:30", ...] ya da bunları dönen çağrılabilir (ayardan dinamik).
    interval: saniye. Aynı ada tekrar kayıt eskisini değiştirir."""
    if (times is None) == (interval is None):
        raise ValueError("times ya da interval'den tam biri verilmeli")
    _jobs[name] = Job(name, coro_fn, times, interval, last_mono=time.monotonic())


def jobs() -> list[str]:
    return list(_jobs)


async def run_due(now: datetime | None = None, mono: float | None = None) -> list[str]:
    now = now or datetime.now()
    mono = time.monotonic() if mono is None else mono
    ran = []
    for job in list(_jobs.values()):
        due = False
        if job.times is not None:
            times = job.times() if callable(job.times) else job.times
            hhmm = now.strftime("%H:%M")
            key = f"{now.date()} {hhmm}"
            if hhmm in times and job.last_key != key:
                job.last_key = key
                due = True
        elif mono - job.last_mono >= job.interval:
            job.last_mono = mono
            due = True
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
