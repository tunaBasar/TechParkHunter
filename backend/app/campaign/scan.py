"""Park taraması arka plan işi: firma listesi -> site tahmini ve doğrulama -> e-posta bulma.

Sunucuda aynı anda tek tarama çalışır (tarayıcı kilidi; ikinci istek 409). İlerleme sayılıdır
(`phase`, `done`, `total`); Durdur hem iptal bayrağını kaldırır hem görevi iptal eder.
Ağ erişen adımlar modül düzeyindeki fonksiyonlardır; testler sahtesini koyar.
Tahmin edilen site app/campaign/verify.py ile firmaya eşleştirilir; doğrulanmamış siteden e-posta
çıkarılmaz. Teknokent listesinden gelen site doğrulanmış sayılır.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timezone
from typing import Callable

from app.storage.models import Company, ScrapedData

log = logging.getLogger(__name__)
EMAIL_TIMEOUT = 120
EMAIL_CONCURRENCY = 3
WEBSITE_CONCURRENCY = 6


class ScanBusy(RuntimeError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def idle_job() -> dict:
    return {"id": None, "kind": "scan", "slug": "", "state": "idle", "phase": "", "done": 0, "total": 0,
            "detail": "", "error": "", "started_at": None, "finished_at": None, "result": None,
            "parks_total": 0, "parks_done": 0, "current_park": None, "results": []}


# ---- ağ adımları (testlerde değiştirilir) ----

async def list_companies(park: dict, on_progress: Callable[[int, int], None],
                         cancelled: Callable[[], bool]) -> list[Company]:
    """Parkın firma listesi. Hazır site tanımı varsa kazıma motoru, yoksa genel liste okuyucu."""
    if not park.get("custom"):
        from app.scraping.config_loader import load_site_config
        from app.scraping.engine import ScrapingEngine

        data, _res = await ScrapingEngine().scrape_site(load_site_config(park["slug"]),
                                                        on_progress=lambda n: on_progress(n, 0))
        return list(data.companies)
    from app.campaign import importer

    async def run(reader):
        return await importer.collect(reader, park["list_url"], park.get("detail_pattern") or None,
                                      on_progress=on_progress, cancelled=cancelled)

    _pattern, firms = await importer.with_playwright(run)
    return [Company(id=importer.company_id(park["slug"], f.name), name=f.name, website=f.website,
                    contact_email=f.email, detail_url=f.detail_url, description=f.description or None)
            for f in firms]


async def guess_website(name: str, city: str) -> str | None:
    from app.campaign import websites

    return await asyncio.to_thread(websites.guess, name, extra_markers=[city] if city else [])


def fetch_page(url: str) -> str | None:
    from app.campaign import websites

    return websites.fetch(url)


async def check_site(c: dict, park: dict) -> dict:
    """Firmanın sitesini denetler ve kaydeder (companies.check_company); güncel kayıt döner."""
    from app.campaign import companies

    return await asyncio.to_thread(companies.check_company, c, park, fetch=lambda u: fetch_page(u))


async def find_email(website: str) -> str | None:
    from app.scraping.contact_finder import find_contact_email

    return await asyncio.wait_for(find_contact_email(website), timeout=EMAIL_TIMEOUT)


# ---- firma kayıtları ----

def has_website(c: dict) -> bool:
    w = (c.get("website") or "").strip()
    return w.startswith("http") or ("." in w and " " not in w and w != "#")


def _company_dbs() -> list[str]:
    from app.platform import tenancy
    from app.platform.db import default_db_path

    paths = [tenancy.shared_db_path(), default_db_path()]
    for uid in tenancy.user_ids():
        paths.append(tenancy.user_db_path(uid))
    return list(dict.fromkeys(paths))


def fill_company_field(company_id: str, field: str, value: str) -> None:
    """Ortak listede ve her kullanıcıda, yalnız boşsa doldurur (elle girilen değer ezilmez)."""
    from pathlib import Path

    from app.platform.db import open_conn

    assert field in ("website", "contact_email")
    for path in _company_dbs():
        if not Path(path).exists():
            continue
        conn = open_conn(path)
        try:
            conn.execute(f"UPDATE companies SET {field}=?, updated_at=CURRENT_TIMESTAMP WHERE id=? AND "
                         f"(COALESCE(TRIM({field}),'') IN ('', '#'))", (value, company_id))
            conn.commit()
        except Exception:  # tablo yoksa
            pass
        finally:
            conn.close()


async def store_companies(park: dict, companies: list[Company]) -> int:
    """Ortak listeye ve bütün kullanıcılara yazar (kullanıcı alanları korunur). Yeni sayısı."""
    from app.campaign import parks
    from app.platform.db import default_db_path
    from app.storage.db import DatabaseManager
    from app.platform.seed import distribute_companies

    for c in companies:
        if not c.description and c.full_description:
            c.description = c.full_description  # detay sayfasının faaliyet metni süzgece girsin
    before = {c["id"] for c in parks.user_companies([park["slug"]])}
    data = ScrapedData(source=park["slug"], source_name=park["name"], scraped_at=datetime.now(timezone.utc),
                       total_companies=len(companies), companies=companies)
    await distribute_companies(data)
    dm = DatabaseManager(default_db_path())
    await dm.init_db()
    await dm.upsert_companies(data)  # çağıran kullanıcı (tek kullanıcılı kurulumda da)
    return len({c.id for c in companies} - before)


# ---- iş ----

_jobs: dict = {}      # kullanıcı -> son iş
_task: asyncio.Task | None = None
_running: dict | None = None
_cancel = {"flag": False}


def _uid():
    from app.platform.tenancy import current_user_id

    return current_user_id()


def current() -> dict:
    return public(dict(_jobs.get(_uid()) or idle_job()))


def busy() -> bool:
    return _task is not None and not _task.done()


async def scan_park(job: dict, park: dict, cancelled: Callable[[], bool]) -> dict:
    """Tek parkı tarar; iptalde CancelledError. Park sonucunu döndürür (mark_scanned dahil)."""
    from app.campaign import parks

    def prog(phase: str, label: str):
        def f(done: int, total: int):
            job.update(phase=phase, done=done, total=total,
                       detail=f"{label} ({done}/{total})" if total else f"{label} ({done})")
        return f

    res = {"found": 0, "new": 0, "websites": 0, "emails": 0}
    job.update(phase="list", done=0, total=0, detail="Firma listesi okunuyor")
    found = await list_companies(park, prog("list", "Firma sayfaları okunuyor"), cancelled)
    if cancelled():
        raise asyncio.CancelledError
    new = await store_companies(park, found)
    res.update(found=len(found), new=new)
    from app.campaign import companies

    await asyncio.to_thread(companies.apply_list_sites, found)

    todo = [c for c in parks.user_companies([park["slug"]]) if not has_website(c)
            and not (c.get("contact_email") or "").strip()]
    step = prog("websites", "Web siteleri aranıyor")
    step(0, len(todo))
    sem = asyncio.Semaphore(WEBSITE_CONCURRENCY)
    done = 0

    async def web(c):
        nonlocal done
        async with sem:
            if cancelled():
                return
            try:
                url = await guess_website(c["name"], park.get("city") or "")
            except Exception:
                url = None
            if url:
                fill_company_field(c["id"], "website", url)
                try:
                    await check_site({**c, "website": url, "website_source": "domain_guess",
                                          "website_verified": None}, park)
                except Exception:
                    log.exception("Site doğrulaması hata verdi: %s", c["id"])
                    companies.set_fields(c["id"], {"website_source": "domain_guess", "website_verified": False,
                                                   "website_reasons": ["Doğrulama yapılamadı"]})
                res["websites"] += 1
            done += 1
            step(done, len(todo))

    await asyncio.gather(*(web(c) for c in todo))
    if cancelled():
        raise asyncio.CancelledError

    # Kaynağı ya da doğrulaması bilinmeyen eski kayıtlar: e-posta aranmadan önce denetlenir.
    legacy = [c for c in parks.user_companies([park["slug"]]) if has_website(c)
              and not (c.get("contact_email") or "").strip() and companies.verified_flag(c) is None]
    step = prog("verify", "Siteler doğrulanıyor")
    step(0, len(legacy))
    for i, c in enumerate(legacy, 1):
        if cancelled():
            raise asyncio.CancelledError
        try:
            await check_site(c, park)
        except Exception:
            log.exception("Site doğrulaması hata verdi: %s", c["id"])
        step(i, len(legacy))

    # Yalnız doğrulanmış (liste, kullanıcı ya da eşiği geçen) siteden e-posta çıkarılır.
    todo = [c for c in parks.user_companies([park["slug"]]) if has_website(c)
            and not (c.get("contact_email") or "").strip() and companies.verified_flag(c) is True]
    step = prog("emails", "E-posta adresleri aranıyor")
    step(0, len(todo))
    sem = asyncio.Semaphore(EMAIL_CONCURRENCY)
    done = 0

    async def mail(c):
        nonlocal done
        async with sem:
            if cancelled():
                return
            site = c["website"] if c["website"].startswith("http") else f"https://{c['website']}"
            try:
                email = await find_email(site)
            except Exception:
                email = None
            if email:
                email = email.strip().lower()
                fill_company_field(c["id"], "contact_email", email)
                companies.refresh_email_warning({**c, "contact_email": email})
                res["emails"] += 1
            done += 1
            step(done, len(todo))

    await asyncio.gather(*(mail(c) for c in todo))
    if cancelled():
        raise asyncio.CancelledError
    parks.mark_scanned(park["slug"])
    res["with_email"] = sum(1 for c in parks.user_companies([park["slug"]])
                            if (c.get("contact_email") or "").strip())
    return res


async def run_verify(job: dict, slugs: list[str]) -> None:
    """Var olan firma kayıtlarının sitelerini bir kez yeniden doğrular (kind 'verify')."""
    from app.campaign import companies

    flag = job["_cancel"]
    cancelled = lambda: flag["flag"]  # noqa: E731

    def prog(done: int, total: int):
        job.update(phase="verify", done=done, total=total, detail=f"Siteler doğrulanıyor ({done}/{total})")

    try:
        stats = await companies.reverify(slugs or None, prog, cancelled, fetch=lambda u: fetch_page(u))
        if cancelled():
            raise asyncio.CancelledError
        job["result"] = stats
        job.update(state="done", detail=f"{stats['checked']} site denetlendi, {stats['unverified']} doğrulanmadı, "
                                        f"{stats['email_warnings']} e-posta uyarısı.")
    except asyncio.CancelledError:
        job.update(state="cancelled", detail="Doğrulama durduruldu.")
    except Exception as exc:
        log.exception("Site doğrulaması hata verdi")
        job.update(state="error", error=f"Doğrulama başarısız: {type(exc).__name__}: {exc}"[:300])
    finally:
        job["finished_at"] = _now()


def start_verify(slugs: list[str]) -> dict:
    """Yeniden doğrulama işini başlatır (taramayla aynı kilit: aynı anda tek iş)."""
    global _task, _running
    if busy():
        raise ScanBusy("Başka bir teknokent taraması ya da doğrulama sürüyor; bitmesini bekle ya da durdur.")
    mine = _jobs.get(_uid())
    if mine and mine["state"] == "running":
        raise ScanBusy("Kampanya taslak işin sürüyor; bitmesini bekle ya da durdur.")
    cancel_flag = {"flag": False}
    globals()["_cancel"] = cancel_flag
    job = {**idle_job(), "id": uuid.uuid4().hex[:12], "kind": "verify", "slug": (slugs or [""])[0],
           "state": "running", "phase": "verify", "detail": "Siteler doğrulanıyor", "started_at": _now(),
           "owner": _uid(), "parks_total": 0, "parks_done": 0, "current_park": None, "results": [],
           "result": None, "_cancel": cancel_flag}
    _jobs[_uid()] = job
    _running = job
    _task = asyncio.create_task(run_verify(job, list(slugs or [])))
    job["_task"] = _task
    return public(job)


async def run(job: dict, plist: list[dict]) -> None:
    """Parkları sırayla tarar. Bir parkın hatası işi durdurmaz; Durdur biten parkları korur."""
    flag = _cancel
    cancelled = lambda: flag["flag"]  # noqa: E731
    agg = job["result"]
    try:
        for park in plist:
            job["current_park"] = {"slug": park["slug"], "name": park["name"]}
            job["slug"] = park["slug"]
            try:
                r = await scan_park(job, park, cancelled)
                for k in ("found", "new", "websites", "emails"):
                    agg[k] += r[k]
                job["results"].append({"slug": park["slug"], "name": park["name"], "found": r["found"],
                                       "new": r["new"], "with_email": r["with_email"]})
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.exception("Kampanya taraması hata verdi: %s", park["slug"])
                job["results"].append({"slug": park["slug"], "name": park["name"], "found": 0, "new": 0,
                                       "with_email": 0,
                                       "error": f"{type(exc).__name__}: {exc}"[:200]})
            job["parks_done"] += 1
        failed = [r for r in job["results"] if r.get("error")]
        job["current_park"] = None
        if failed and len(failed) == len(plist):
            job.update(state="error", error=f"Tarama başarısız: {failed[0]['error']}"[:300])
        else:
            job.update(state="done", detail=f"{agg['found']} firma, {agg['new']} yeni, {agg['websites']} site, "
                                            f"{agg['emails']} e-posta bulundu.")
    except asyncio.CancelledError:
        job.update(state="cancelled", detail="Tarama durduruldu.")
    except Exception as exc:
        log.exception("Kampanya taraması hata verdi")
        job.update(state="error", error=f"Tarama başarısız: {type(exc).__name__}: {exc}"[:300])
    finally:
        job["finished_at"] = _now()


def start(park_or_list) -> dict:
    """Taramayı başlatır (tek park ya da park listesi). Başka tarama sürüyorsa ScanBusy."""
    global _task, _running
    plist = [park_or_list] if isinstance(park_or_list, dict) else list(park_or_list)
    if busy():
        raise ScanBusy("Başka bir teknokent taraması sürüyor; bitmesini bekle ya da durdur.")
    mine = _jobs.get(_uid())
    if mine and mine["state"] == "running":
        raise ScanBusy("Kampanya taslak işin sürüyor; bitmesini bekle ya da durdur.")
    _cancel = {"flag": False}
    globals()["_cancel"] = _cancel
    job = {**idle_job(), "id": uuid.uuid4().hex[:12], "slug": plist[0]["slug"], "state": "running",
           "started_at": _now(), "owner": _uid(), "parks_total": len(plist), "parks_done": 0,
           "current_park": {"slug": plist[0]["slug"], "name": plist[0]["name"]}, "results": [],
           "result": {"found": 0, "new": 0, "websites": 0, "emails": 0}}
    _jobs[_uid()] = job
    _running = job
    _task = asyncio.create_task(run(job, plist))
    job["_task"], job["_cancel"] = _task, _cancel
    return public(job)


def cancel() -> dict:
    job = _jobs.get(_uid())
    task = job.get("_task") if job else None
    if job and job["state"] == "running" and task is not None and not task.done():
        job["_cancel"]["flag"] = True
        job.update(state="cancelled", detail="Durduruluyor.")
        task.cancel()
    return public(job) if job else idle_job()


def public(job: dict) -> dict:
    return {k: v for k, v in job.items() if k != "owner" and not k.startswith("_")}


async def wait() -> None:
    """Testler için: çalışan taramanın bitmesini bekler."""
    if _task is not None:
        try:
            await _task
        except BaseException:
            pass


def reset() -> None:
    global _task, _running
    _jobs.clear()
    _task = None
    _running = None
    _cancel["flag"] = False
