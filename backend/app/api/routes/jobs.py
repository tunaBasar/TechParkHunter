import json
import hashlib
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.api.deps import get_job_store, get_settings
from app.config import Settings
from app.cv.inventory import InventoryError
from app.cv.render import render_pdf
from app.jobs.models import JobStatus, JobStore
from app.jobs.manual import ManualJobError, build_manual_job, manual_job_id
from app.jobs.service import collect_and_score, cv_context, job_text, score_posting, score_text
from app.jobs.sources import describe_sources, update_source

router = APIRouter()
ats_router = APIRouter()


def _ctx_optional(settings: Settings):
    """CV envanteri henüz yoksa (yeni kullanıcı) None: ilan puansız kaydedilir."""
    from pathlib import Path

    if not Path(settings.CV_INVENTORY_PATH).exists():
        return None
    return _ctx(settings)


def _ctx(settings: Settings):
    try:
        return cv_context(settings.CV_INVENTORY_PATH)
    except InventoryError as exc:
        raise HTTPException(400, str(exc)) from exc


def _ats_summary(job) -> dict:
    tailored = (job.ats or {}).get("tailored", {})
    return {
        "base_score": (job.ats or {}).get("base", {}).get("score"),
        "score": tailored.get("score"),
        "signals": tailored.get("signals", tailored.get("knockouts", [])),
        "knockouts": [],  # eleme kaldırıldı; geriye dönük uyumluluk için boş
        "flags": tailored.get("flags", []),
        "matched": tailored.get("matched_labels", []),
        "missing": tailored.get("missing_entirely_labels", []),
        "lang": (job.ats or {}).get("lang"),
    }


async def _known_sites() -> dict[str, str]:
    """Kampanya firma kayıtlarındaki web siteleri (ad anahtarı -> site)."""
    import aiosqlite

    from app.api.deps import get_db
    from app.jobs.company_domain import name_key

    try:
        async with aiosqlite.connect(get_db().db_path) as db:
            cur = await db.execute("SELECT name, website FROM companies WHERE website IS NOT NULL AND website != ''")
            return {name_key(n): w for n, w in await cur.fetchall() if n}
    except Exception:
        return {}


def _company_domain(job, sites: dict[str, str]) -> str | None:
    from app.jobs.company_domain import company_domain

    return company_domain(job.company, job.apply_url, sites)


def _summary(job, sites: dict[str, str] | None = None) -> dict:
    d = job.model_dump(mode="json")
    d["company_domain"] = _company_domain(job, sites or {})
    d["description"] = (job.description or "")[:400]
    d["ats"] = _ats_summary(job)
    return d


class CollectRequest(BaseModel):
    sources: Optional[list[str]] = None


class JobUpdate(BaseModel):
    status: Optional[JobStatus] = None
    notes: Optional[str] = None


@router.get("/")
async def list_jobs(
    status: Optional[str] = None,
    source: Optional[str] = None,
    min_score: Optional[int] = None,
    q: Optional[str] = None,
    hide_knocked_out: bool = False,
    decision: Optional[Literal["apply", "maybe", "skip"]] = None,
    sort: Optional[Literal["fit"]] = None,
    limit: int = 100,
    offset: int = 0,
    store: JobStore = Depends(get_job_store),
):
    """`sort=fit`: yapay zeka uyum puanı azalan, sonra değerlendirilmemişler, en sonda ön süzgeç."""
    jobs, total = await store.list(status, source, min_score, q, hide_knocked_out, limit, offset,
                                   decision=decision, sort=sort)
    sites = await _known_sites()
    return {"jobs": [_summary(j, sites) for j in jobs], "total": total}


@router.get("/sources")
async def list_sources(settings: Settings = Depends(get_settings)):
    return describe_sources(settings.DATA_DIR)


class SourceUpdate(BaseModel):
    enabled: Optional[bool] = None
    queries: Optional[list[str]] = None
    locations: Optional[list[str]] = None
    location: Optional[str] = None
    max_pages: Optional[int] = None
    max_details: Optional[int] = None
    max_queries: Optional[int] = None
    require_login: Optional[bool] = None
    remote_only: Optional[bool] = None


@router.put("/sources/{source_id}")
async def put_source(source_id: str, update: SourceUpdate, settings: Settings = Depends(get_settings)):
    changes = update.model_dump(exclude_none=True)
    try:
        return update_source(settings.DATA_DIR, source_id, changes)
    except KeyError:
        raise HTTPException(404, "Kaynak bulunamadı")
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@router.post("/collect")
async def collect(
    request: CollectRequest,
    store: JobStore = Depends(get_job_store),
    settings: Settings = Depends(get_settings),
):
    _ctx_optional(settings)  # bozuk envanter 400; hiç yoksa puansız toplanır
    return await collect_and_score(settings.DATA_DIR, settings.CV_INVENTORY_PATH, store,
                                   request.sources)


class ManualJob(BaseModel):
    url: Optional[str] = None
    text: Optional[str] = None
    title: Optional[str] = None
    company: Optional[str] = None
    location: Optional[str] = None


@router.post("/manual")
async def add_manual_job(
    body: ManualJob,
    store: JobStore = Depends(get_job_store),
    settings: Settings = Depends(get_settings),
):
    """URL ya da yapıştırılan metinden ilan oluşturur, puanlar, kaydeder. Aynı URL → mevcut id."""
    if body.url and not body.text:
        existing = manual_job_id(body.url)
        if await store.get(existing):
            return {"id": existing, "existing": True}
    try:
        job = await build_manual_job(body.url or "", body.text or "", body.title or "",
                                     body.company or "", body.location or "")
    except ManualJobError as exc:
        raise HTTPException(422, str(exc))
    if await store.get(job.id):
        return {"id": job.id, "existing": True}
    ctx = _ctx_optional(settings)
    scored = score_posting(ctx, job) if ctx else job
    await store.upsert([scored])
    return {"id": scored.id, "existing": False}


KNOWN_IDS_DAYS = 30
KNOWN_IDS_MAX = 500


@router.get("/phone-sources")
async def phone_sources(settings: Settings = Depends(get_settings),
                        store: JobStore = Depends(get_job_store)):
    """Telefonun kendi tarayıcısında açacağı arama adresleri; YALNIZ telefonu bekleyen bir arama
    çalışması (status `waiting_phone`) varken dolu döner, her öğede `run_id` bulunur. Çalışma yokken
    boş liste: eski uygulamalar açılışta kendiliğinden toplama yapmaz. Arama planı varsa LinkedIn
    (jobs-guest) ve Indeed adresleri plandan (bildirim ipuçlarından gelen ek sorgularla) üretilir;
    yoksa eski davranış (Indeed kaynak ayarındaki sorgular). Son tamamlanmış arama 24 saatten
    yeniyse pencere 1 gün. Her sitede `known_ids`: kullanıcının o siteden son 30 günde kaydettiği
    external_id'ler (en çok 500, yeni önce); telefon bunların ayrıntısını çekmez."""
    from app.jobs import search_plan as sp
    from app.jobs.collectors.indeed import build_url
    from app.jobs.sources import load_sources
    from app.search import runs

    run = runs.waiting_phone_run()
    if not run:
        return []
    runs.phone_touch()
    since = (datetime.now(timezone.utc) - timedelta(days=KNOWN_IDS_DAYS)).isoformat()

    async def tag(items):
        out = []
        for i in items:
            known = await store.known_external_ids([i["site"], f"{i['site']}_phone"], since,
                                                   KNOWN_IDS_MAX)
            out.append({**i, "run_id": run["id"], "known_ids": known})
        return out
    plan = runs.phone_plan_with_extras(sp.load_plan(), run["extra_queries"])
    if plan:
        return await tag(sp.phone_urls(plan, recent=runs.last_done_recent()))

    src = next((x for x in load_sources(settings.DATA_DIR).get("sources", []) if x.get("id") == "indeed"), None)
    if not src:
        return []
    queries = [str(q).strip() for q in (src.get("queries") or []) if str(q).strip()][:10]
    locs = src.get("locations") or ([src["location"]] if src.get("location") else [])
    locs = [str(x).strip() for x in locs if str(x).strip()][:5] or [""]
    urls = [build_url(src, q, loc, 0) for q in queries for loc in locs][:30]
    return await tag([{"site": "indeed", "urls": urls, "max_per_url": 30}]) if urls else []


class IngestJob(BaseModel):
    external_id: str = Field(min_length=1, max_length=128)
    title: str = Field(min_length=1, max_length=300)
    company: str = Field(default="", max_length=200)
    location: str = Field(default="", max_length=200)
    url: str = Field(min_length=1, max_length=2000)
    description: str = Field(default="", max_length=20000)
    posted_at: Optional[str] = Field(default=None, max_length=64)


class IngestBody(BaseModel):
    site: str = Field(max_length=40)
    jobs: list[IngestJob] = Field(max_length=200)


@router.post("/ingest")
async def ingest_jobs(
    body: IngestBody,
    store: JobStore = Depends(get_job_store),
    settings: Settings = Depends(get_settings),
):
    """Telefonun topladığı ilanları kullanıcının DB'sine yazar (kaynak `<site>_phone`)."""
    from urllib.parse import urlsplit

    from app.jobs.models import JobPosting
    from app.live.sites import SITE_BY_NAME

    from app.search import runs as search_runs

    info = SITE_BY_NAME.get(body.site)
    if info is None or not info.get("phone_collect"):
        raise HTTPException(400, "Bu site için telefondan ilan toplama desteklenmiyor.")
    search_runs.phone_touch()  # telefon canlı: bekleyen aramanın zaman aşımı uzar
    from app.jobs.prefilter import apply_prefilter
    from app.platform import activity

    domains = info.get("domains") or []
    source = f"{body.site}_phone"
    ctx = _ctx_optional(settings)
    seen: set[str] = set()
    postings, skipped = [], 0
    for j in body.jobs:
        p = urlsplit(j.url.strip())
        host = (p.hostname or "").lower()
        ok = p.scheme == "https" and any(host == d or host.endswith("." + d) for d in domains)
        eid = j.external_id.strip()
        url = j.url.strip()
        if body.site == "linkedin":
            # LinkedIn: ilan kimliği rakam; adres kanonik /jobs/view/<id> (izleme parametresiz).
            m = re.search(r"(\d{6,})", eid) if ok else None
            eid = m.group(1) if m else ""
            url = f"https://www.linkedin.com/jobs/view/{eid}"
        if not ok or not eid or not j.title.strip() or eid in seen:
            skipped += 1
            continue
        seen.add(eid)
        job = JobPosting(source=source, external_id=eid, url=url, title=j.title.strip(),
                         company=j.company.strip(), location=j.location.strip(),
                         description=j.description, posted_at=j.posted_at,
                         apply_url=url if body.site == "linkedin" else "")
        postings.append(score_posting(ctx, job) if ctx else job)
    postings = apply_prefilter(postings)  # açık bölge kısıtı: yapay zekaya gitmeden elenir
    created = 0
    for job in postings:
        if await store.get(job.id) is None:
            created += 1
    if postings:
        await store.upsert(postings)
        search_runs.phone_ingested()  # süren aramanın değerlendirme kuyruğu yeni ilanlara bakar
    try:
        search_runs.phone_late_ingest(len(postings))
    except Exception:  # noqa: BLE001
        pass
    try:
        activity.record_collect({info["label"]: created},
                                {body.site: {"found": len(postings), "new": created}})
    except Exception:  # noqa: BLE001  günlük yazılamasa da ilanlar kaydedildi
        pass
    return {"received": len(body.jobs), "created": created, "updated": len(postings) - created,
            "skipped": skipped}


@router.get("/lookup")
async def lookup_job(url: str = "", store: JobStore = Depends(get_job_store)):
    """Açık sekmenin URL'sini kullanıcının ilanlarıyla eşleştirir (url ve apply_url)."""
    import aiosqlite

    from app.jobs.manual import normalize_url

    raw = (url or "").strip()
    if not raw or len(raw) > 2000:
        return {"job_id": None}

    def norm(u: str) -> str:
        try:
            return normalize_url(u) if u else ""
        except Exception:
            return ""

    target = norm(raw)
    if not target:
        return {"job_id": None}
    async with aiosqlite.connect(store.db_path) as db:
        cur = await db.execute("SELECT id, url, apply_url FROM jobs ORDER BY collected_at DESC")
        rows = await cur.fetchall()
    for jid, u, au in rows:
        if target in (norm(u or ""), norm(au or "")):
            return {"job_id": jid}
    return {"job_id": None}


@router.get("/eval-stats")
async def eval_stats(store: JobStore = Depends(get_job_store)):
    """Açık ilanlarda (skipped/applied değil, ön süzgeç hariç) değerlendirme sayıları.
    `outdated_evals`: eski yöntemle (score_version 2 değil) puanlanmış olanlar."""
    import aiosqlite

    from app.ai.evaluate import is_current
    from app.jobs.prefilter import is_prefilter_eval

    async with aiosqlite.connect(store.db_path) as db:
        hsql, hparams = store.hidden_clause()
        cur = await db.execute("SELECT ai_eval FROM jobs WHERE COALESCE(status, 'new') "
                               "NOT IN ('skipped', 'applied')" + (f" AND {hsql}" if hsql else ""), hparams)
        rows = await cur.fetchall()
    from app.ai.evaluate import evaluating

    out = {"outdated_evals": 0, "evaluated": 0, "unevaluated": 0, "evaluating": evaluating()}
    for (raw,) in rows:
        try:
            ev = json.loads(raw or "{}")
        except ValueError:
            ev = {}
        if not ev.get("decision"):
            out["unevaluated"] += 1
        elif is_prefilter_eval(ev):
            continue
        elif is_current(ev):
            out["evaluated"] += 1
        else:
            out["outdated_evals"] += 1
    return out


@router.get("/{job_id}")
async def get_job(job_id: str, store: JobStore = Depends(get_job_store)):
    job = await store.get(job_id)
    if not job:
        raise HTTPException(404, "İlan bulunamadı")
    d = job.model_dump(mode="json")
    # Yalnızca ekleme: ham `ats` (base, tailored, ...) aynen kalır, listedeki özet alanları
    # (score, base_score, signals, flags, matched, missing, ...) aynı adlarla yanına eklenir.
    d["ats"] = {**_ats_summary(job), **(d.get("ats") or {})}
    d["company_domain"] = _company_domain(job, await _known_sites())
    return d


@router.patch("/{job_id}")
async def update_job(job_id: str, update: JobUpdate, store: JobStore = Depends(get_job_store)):
    fields = update.model_dump(exclude_none=True)
    if not fields or not await store.update(job_id, fields):
        raise HTTPException(404, "İlan bulunamadı ya da değişiklik yok")
    return {"success": True}


def _job_cv_path(settings: Settings, job_id: str) -> Path:
    return Path(settings.DATA_DIR) / "applications" / "jobs" / job_id / settings.CV_ATTACHMENT_NAME


@router.post("/{job_id}/cv")
async def build_job_cv(
    job_id: str,
    store: JobStore = Depends(get_job_store),
    settings: Settings = Depends(get_settings),
):
    """İlana özel CV PDF'ini üretir (envanterden seçim, tek sayfa)."""
    job = await store.get(job_id)
    if not job:
        raise HTTPException(404, "İlan bulunamadı")
    ctx = _ctx(settings)
    lang = (job.ats or {}).get("lang") or "en"
    doc, info = await render_pdf(ctx.inventory, _job_cv_path(settings, job_id), job_text(job), lang)
    return {"pdf_url": f"/api/jobs/{job_id}/cv.pdf", "render": info, "selection": doc.selection}


@router.get("/{job_id}/cv.pdf")
async def download_job_cv(job_id: str, settings: Settings = Depends(get_settings)):
    path = _job_cv_path(settings, job_id)
    if not path.exists():
        raise HTTPException(404, "Önce CV üretin")
    return FileResponse(path, media_type="application/pdf", filename=settings.CV_ATTACHMENT_NAME)


# --- Serbest metinle ATS kontrolü (LinkedIn vb. bir ilanı yapıştırmak için) ---


class AtsCheckRequest(BaseModel):
    text: str
    title: str = ""
    location: str = ""
    lang: Optional[str] = None


def _adhoc_key(req: AtsCheckRequest) -> str:
    return hashlib.sha1(f"{req.title}\n{req.location}\n{req.text}".encode()).hexdigest()[:16]


@ats_router.post("/check")
async def ats_check(req: AtsCheckRequest, settings: Settings = Depends(get_settings)):
    if len(req.text.strip()) < 50:
        raise HTTPException(400, "İlan metni çok kısa")
    ctx = _ctx(settings)
    text = "\n".join(x for x in (req.title, f"Location: {req.location}" if req.location else "",
                                 req.text) if x)
    return score_text(ctx, text, title=req.title, location=req.location, lang=req.lang)


@ats_router.post("/cv")
async def ats_cv(req: AtsCheckRequest, settings: Settings = Depends(get_settings)):
    ctx = _ctx(settings)
    text = "\n".join(x for x in (req.title, req.text) if x)
    lang = req.lang or score_text(ctx, text, title=req.title)["lang"]
    key = _adhoc_key(req)
    path = Path(settings.DATA_DIR) / "applications" / "adhoc" / key / settings.CV_ATTACHMENT_NAME
    doc, info = await render_pdf(ctx.inventory, path, text, lang)
    return {"pdf_url": f"/api/ats/cv/{key}.pdf", "render": info, "selection": doc.selection}


@ats_router.get("/cv/{key}.pdf")
async def ats_cv_download(key: str, settings: Settings = Depends(get_settings)):
    if not key.isalnum():
        raise HTTPException(400, "Geçersiz anahtar")
    path = Path(settings.DATA_DIR) / "applications" / "adhoc" / key / settings.CV_ATTACHMENT_NAME
    if not path.exists():
        raise HTTPException(404, "CV bulunamadı")
    return FileResponse(path, media_type="application/pdf", filename=settings.CV_ATTACHMENT_NAME)
