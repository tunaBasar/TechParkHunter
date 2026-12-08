"""İlanları toplama + ATS puanlama servisi.

Her ilan iki kez puanlanır:
- `base`: mevcut CV ile (CV.pdf'in içeriği, envanterin tamamı),
- `tailored`: envanterden ilana göre seçilmiş CV ile (gönderilecek olan).
`ats_score` = tailored puan; arayüz ikisini de gösterir.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from app.ats.engine import detect_language, score_job
from app.cv.inventory import InventoryError, inventory_skills, load_inventory, tailor
from app.jobs.models import JobPosting, JobStore
from app.jobs.sources import collect_all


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
                            only: list[str] | None = None) -> dict:
    jobs, report = await collect_all(data_dir, only)
    try:
        ctx = cv_context(inventory_path)
    except InventoryError:
        if Path(inventory_path).exists():
            raise
        ctx = None  # yeni kullanıcı: CV envanteri yok, ilanlar puansız kaydedilir
    scored = [score_posting(ctx, j) for j in jobs] if ctx else jobs
    new = await store.upsert(scored)
    return {"collected": len(scored), "new": new, "sources": report.per_source}
