"""İlanları toplama + ATS puanlama servisi.

Her ilan iki kez puanlanır:
- `base`: mevcut CV ile (CV.pdf'in içeriği, envanterin tamamı),
- `tailored`: envanterden ilana göre seçilmiş CV ile (gönderilecek olan).
`ats_score` = tailored puan; arayüz ikisini de gösterir.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from app.ats.engine import detect_language, score_job
from app.cv.inventory import InventoryError, inventory_skills, load_inventory, tailor
from app.jobs.models import JobPosting, JobStore
from app.jobs.prefilter import apply_prefilter
from app.jobs.sources import collect_all

logger = logging.getLogger(__name__)


@dataclass
class CvContext:
    inventory: dict
    skills: set[str]
    base_text: dict[str, str]
    mtime: float


_ctx_cache: dict[str, CvContext] = {}


def cv_context(inventory_path: str) -> CvContext:
    """Envanteri bir kez yükler; dosya değişince yeniden yükler."""
    path = Path(inventory_path)
    mtime = path.stat().st_mtime if path.exists() else 0
    cached = _ctx_cache.get(str(path))
    if cached and cached.mtime == mtime:
        return cached
    inv = load_inventory(path)
    ctx = CvContext(
        inventory=inv,
        skills=inventory_skills(inv),
        base_text={lang: tailor(inv, "", lang).to_text() for lang in ("tr", "en")},
        mtime=mtime,
    )
    _ctx_cache[str(path)] = ctx
    return ctx


def job_text(job: JobPosting) -> str:
    return "\n".join(x for x in (job.title, f"Location: {job.location}" if job.location else "",
                                 job.description) if x)


def score_text(ctx: CvContext, text: str, title: str = "", location: str = "",
               lang: str | None = None) -> dict:
    lang = lang or detect_language(text)
    base = score_job(text, ctx.base_text[lang], ctx.skills, title=title, location=location)
    doc = tailor(ctx.inventory, text, lang)
    tailored = score_job(text, doc.to_text(), ctx.skills, title=title, location=location)
    return {"lang": lang, "base": base.to_dict(), "tailored": tailored.to_dict(),
            "selection": doc.selection}


def score_posting(ctx: CvContext, job: JobPosting) -> JobPosting:
    ats = score_text(ctx, job_text(job), title=job.title, location=job.location)
    return job.model_copy(update={"ats": ats, "ats_score": ats["tailored"]["score"]})


async def collect_and_score(data_dir: str, inventory_path: str, store: JobStore,
                            only: list[str] | None = None, *, recent: bool = False,
                            on_running=None) -> dict:
    stored = await _stored_details(store)
    jobs, report = await collect_all(data_dir, only, skip_detail=set(stored), recent=recent,
                                     on_running=on_running)
    jobs = [_with_stored(j, stored.get(j.id)) for j in jobs]
    try:
        ctx = cv_context(inventory_path)
    except InventoryError:
        if Path(inventory_path).exists():
            raise
        ctx = None  # yeni kullanıcı: CV envanteri yok, ilanlar puansız kaydedilir
    scored = [score_posting(ctx, j) for j in jobs] if ctx else jobs
    scored = apply_prefilter(scored)  # açık bölge kısıtı: yapay zekaya gitmeden elenir
    scored = await _keep_or_resolve_apply_urls(store, scored)
    known = await _known_ids(store)
    new = await store.upsert(scored)
    _record_collect(data_dir, scored, known, report)
    return {"collected": len(scored), "new": new, "sources": report.per_source}


async def _stored_details(store: JobStore) -> dict[str, tuple]:
    """Açıklaması kayıtlı ilanlar: {id: (description, apply_type, apply_url)}. Toplayıcı bunların
    ayrıntı sayfasını yeniden açmaz; puanlama kayıtlı açıklamayla yapılır."""
    import aiosqlite

    try:
        async with aiosqlite.connect(store.db_path) as db:
            cur = await db.execute("SELECT id, description, apply_type, apply_url FROM jobs "
                                   "WHERE length(COALESCE(description,'')) >= 80")
            return {r[0]: (r[1], r[2], r[3]) for r in await cur.fetchall()}
    except Exception:  # noqa: BLE001  tablo yoksa hiçbiri
        return {}


def _with_stored(job: JobPosting, stored: tuple | None) -> JobPosting:
    if not stored or len(job.description or "") >= len(stored[0] or ""):
        return job
    upd = {"description": stored[0]}
    from app.jobs.models import ApplyType

    try:
        kind = ApplyType(stored[1])
    except ValueError:
        kind = ApplyType.UNKNOWN
    if kind != ApplyType.UNKNOWN:
        upd["apply_type"] = kind
    if stored[2]:
        upd["apply_url"] = stored[2]
    return job.model_copy(update=upd)


async def _known_ids(store: JobStore) -> set[str]:
    import aiosqlite

    try:
        async with aiosqlite.connect(store.db_path) as db:
            cur = await db.execute("SELECT id FROM jobs WHERE COALESCE(updated_at,'') != 'seed'")
            return {r[0] for r in await cur.fetchall()}
    except Exception:  # noqa: BLE001  tablo yoksa hepsi yeni
        return set()


def _record_collect(data_dir: str, jobs: list[JobPosting], known: set[str], report) -> None:
    """Etkinlik günlüğüne kaynak başına yeni ilan sayısı ve site başına son toplama."""
    from app.jobs.sources import load_sources
    from app.live.sites import SITE_BY_NAME
    from app.platform import activity

    try:
        srcs = {s["id"]: s for s in load_sources(data_dir).get("sources", [])}
        by_label: dict[str, int] = {}
        by_site: dict[str, dict] = {}
        for sid, rep in report.per_source.items():
            if rep.get("status") != "ok":
                continue
            src = srcs.get(sid, {})
            label = SITE_BY_NAME.get(src.get("type"), {}).get("label") or src.get("name") or sid
            n_new = sum(1 for j in jobs if j.source == sid and j.id not in known)
            by_label[label] = by_label.get(label, 0) + n_new
            if src.get("type") in SITE_BY_NAME:
                by_site[src["type"]] = {"found": rep.get("found", 0), "new": n_new}
        activity.record_collect(by_label, by_site)
    except Exception:  # noqa: BLE001  günlük yazılamasa da toplama sürer
        logger.exception("Toplama olayı yazılamadı")


async def _keep_or_resolve_apply_urls(store: JobStore, jobs: list[JobPosting]) -> list[JobPosting]:
    """Toplayıcı sitelerin ilanlarında gerçek başvuru adresini korur ya da çözer:
    kayıtlı ilanın çözülmüş adresi yeniden toplamada ezilmez; çözülmemiş ilanlar için
    (sınırlı sayıda, nazik hızda) çözüm denenir. Hata toplamayı durdurmaz."""
    import aiosqlite

    from app.jobs import apply_resolve as ar

    todo = [j for j in jobs if ar.site_of(j.url)]
    if not todo:
        return jobs
    try:
        async with aiosqlite.connect(store.db_path) as db:
            cur = await db.execute("SELECT id, apply_url FROM jobs")
            known = {r[0]: r[1] or "" for r in await cur.fetchall()}
        urls = {}
        for j in todo:
            if ar.is_resolved(known.get(j.id, "")):
                urls[j.id] = (known[j.id], None)  # kaynak işareti kayıtlı satırda kalır
        pending = [j for j in todo if j.id not in urls]
        urls.update({k: (v["url"], v["source"]) for k, v in (await ar.resolve_many(pending)).items()})
    except Exception:  # noqa: BLE001
        logger.exception("Başvuru adresi çözümü atlandı")
        return jobs
    return [j.model_copy(update={"apply_url": urls[j.id][0], "apply_url_source": urls[j.id][1] or ""})
            if j.id in urls else j for j in jobs]
