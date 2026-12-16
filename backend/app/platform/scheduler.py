"""Süreç içi asyncio zamanlayıcı. register_job(name, coro_fn, times=|interval=, scope=).

scope="user" (varsayılan): iş her kullanıcı için ayrı bağlamda çalışır; `times`
çağrılabilirse (kullanıcı ayarı) kullanıcı başına değerlendirilir. Bir
kullanıcının hatası diğerlerini durdurmaz.
scope="shared": iş bir kez, bağlamsız çalışır (yalnız ortak veriye dokunmalı).

Yerel masaüstü: uygulama yalnız açıkken çalışır. Kullanıcı işlerinin son çalışma
zamanı kullanıcı DB'sinde (`scheduler_state`) durur; böylece kapanıp açılınca
aralıklı işler kaldığı yerden sürer (süresi dolduysa ilk turda çalışır) ve
`catch_up=True` saatli işler kaçırılan bugünkü saati açılışta bir kez yetiştirir.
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
    persist: bool = True
    catch_up: bool = False


_jobs: dict[str, Job] = {}
_task: asyncio.Task | None = None


def register_job(name: str, coro_fn: Callable[[], Awaitable], times: Times | None = None,
                 interval: float | None = None, scope: str = "user", *,
                 persist: bool = True, catch_up: bool = False) -> None:
    """times: ["08:30", ...] ya da bunları dönen çağrılabilir (ayardan dinamik).
    interval: saniye. Aynı ada tekrar kayıt eskisini değiştirir."""
    if (times is None) == (interval is None):
        raise ValueError("times ya da interval'den tam biri verilmeli")
    if scope not in ("user", "shared"):
        raise ValueError("scope user ya da shared olmalı")
    _jobs[name] = Job(name, coro_fn, times, interval, last_mono=time.monotonic(), scope=scope,
                      persist=persist, catch_up=catch_up)


# --- kalıcı durum (kullanıcı DB'si) ---------------------------------------------

def init_state() -> None:
    from app.platform.db import connect

    with connect() as c:
        c.execute("CREATE TABLE IF NOT EXISTS scheduler_state (job TEXT PRIMARY KEY, last_run TEXT NOT NULL)")


def get_last_run(name: str) -> datetime | None:
    from app.platform.db import connect

    try:
        with connect() as c:
            r = c.execute("SELECT last_run FROM scheduler_state WHERE job=?", (name,)).fetchone()
    except Exception:  # noqa: BLE001  tablo henüz yok
        return None
    return datetime.fromisoformat(r["last_run"]) if r else None


def set_last_run(name: str, when: datetime) -> None:
    from app.platform.db import connect

    init_state()
    with connect() as c:
        c.execute("INSERT INTO scheduler_state (job, last_run) VALUES (?,?) "
                  "ON CONFLICT(job) DO UPDATE SET last_run=excluded.last_run", (name, when.isoformat()))


def _interval_due_persisted(job: Job, now: datetime) -> bool:
    last = get_last_run(job.name)
    if last is None:
        return True
    return (now - last).total_seconds() >= job.interval


def _catch_up_due(job: Job, now: datetime) -> bool:
    """Bugün geçmiş en son saat, son çalışmadan sonraysa (uygulama o saatte kapalıydı)."""
    times = job.times() if callable(job.times) else job.times
    past = sorted(t for t in (times or []) if t <= now.strftime("%H:%M"))
    if not past:
        return False
    h, m = map(int, past[-1].split(":"))
    slot = now.replace(hour=h, minute=m, second=0, microsecond=0)
    last = get_last_run(job.name)
    return last is None or last < slot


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
                if job.times is None:
                    due = _interval_due_persisted(job, now) if job.persist else interval_due
                else:
                    due = _times_due(job, now, job.user_keys, uid)
                    if not due and job.catch_up and not job.user_keys.get(("caught", uid)):
                        job.user_keys[("caught", uid)] = True
                        due = _catch_up_due(job, now)
                if not due:
                    continue
                ran = True
                if job.persist:
                    set_last_run(job.name, now)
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
