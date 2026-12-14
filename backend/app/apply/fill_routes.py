"""Doldurma motoru uçları: profil, fill-context, cevaplar, kayıtlı cevaplar, gözlenen başvuru,
Easy Apply onayları, URL kaydetme. apply_routes.include ile bağlanır."""

from __future__ import annotations

from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.api.deps import get_job_store, get_settings
from app.apply import batches
from app.apply import easy_apply as ea
from app.apply import fill
from app.apply import packets as pk
from app.config import Settings
from app.jobs.models import JobStore

router = APIRouter()


@router.get("/fill/profile")
async def fill_profile():
    return fill.fill_profile()


@router.get("/jobs/{job_id}/fill-context")
async def fill_context(job_id: str):
    job = await pk.job_store().get(job_id)
    if job is None:
        raise HTTPException(404, "İlan bulunamadı.")
    p = pk.get_packet_for_job(job_id)
    packet = None
    if p is not None:
        packet = {"id": p["id"], "status": p["status"], "lang": p.get("lang") or "",
                  "cover_letter": p.get("cover_letter") or "",
                  "answers": [{"question": a.get("question", ""), "answer": a.get("answer", "")}
                              for a in p.get("answers") or []],
                  "cv_url": p.get("cv_url") or ""}
    return {"job": {"id": job.id, "title": job.title, "company": job.company, "url": job.url,
                    "apply_url": job.apply_url or job.url, "source": job.source},
            "packet": packet, "saved_answers": fill.list_saved(), "easy_apply": ea.status(),
            "batch": batches.fill_batch_info(job.id)}


class Question(BaseModel):
    key: str = Field(min_length=1, max_length=128)
    label: str = Field(default="", max_length=500)
    type: str = Field(default="text", max_length=40)
    required: bool = False
    options: Optional[list[str]] = Field(default=None, max_length=200)


class AnswersBody(BaseModel):
    job_id: Optional[str] = Field(default=None, max_length=128)
    url: str = Field(default="", max_length=2000)
    lang: Optional[Literal["tr", "en"]] = None
    questions: list[Question] = Field(max_length=fill.MAX_QUESTIONS)


@router.post("/fill/answers")
async def fill_answers(body: AnswersBody):
    try:
        answers = await fill.answer_questions(body.job_id, body.url, body.lang,
                                              [q.model_dump() for q in body.questions])
    except fill.AnswersRateLimited as exc:
        return JSONResponse(status_code=429, headers={"Retry-After": str(exc.retry_after)}, content={
            "detail": "Bu ilan için yapay zeka cevap sınırına ulaşıldı (10 dakikada 3). Biraz sonra yeniden dene "
                      "ya da soruları elle doldur.", "retry_after": exc.retry_after})
    return {"answers": answers}


class SavedItem(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    value: str = Field(min_length=1, max_length=fill.MAX_VALUE)


class SavedBody(BaseModel):
    items: list[SavedItem] = Field(min_length=1, max_length=50)


class SavedPatch(BaseModel):
    value: str = Field(min_length=1, max_length=fill.MAX_VALUE)


@router.get("/fill/saved-answers")
async def saved_list():
    return fill.list_saved()


@router.post("/fill/saved-answers")
async def saved_post(body: SavedBody):
    saved, rejected = fill.upsert_saved([i.model_dump() for i in body.items])
    if not saved and rejected:
        raise HTTPException(422, "Şifre, kimlik numarası gibi sorular ya da boş değerler kaydedilmez.")
    return {"ok": True, "items": saved, "rejected": rejected}


@router.patch("/fill/saved-answers/{answer_id}")
async def saved_patch(answer_id: int, body: SavedPatch):
    r = fill.patch_saved(answer_id, body.value)
    if r is None:
        raise HTTPException(404, "Kayıtlı cevap bulunamadı.")
    return r


@router.delete("/fill/saved-answers/{answer_id}")
async def saved_delete(answer_id: int):
    if not fill.delete_saved(answer_id):
        raise HTTPException(404, "Kayıtlı cevap bulunamadı.")
    return {"ok": True}


class ObservedBody(BaseModel):
    job_id: Optional[str] = Field(default=None, max_length=128)
    url: str = Field(default="", max_length=2000)
    company: Optional[str] = Field(default=None, max_length=200)
    title: Optional[str] = Field(default=None, max_length=300)
    ats: Optional[str] = Field(default=None, max_length=60)
    evidence: Literal["submit_click", "form_submit", "success_text", "url_change"]
    via: Literal["in_app", "easy_apply"]


@router.post("/applications/observed")
async def applications_observed(body: ObservedBody):
    if not body.job_id and not body.url:
        raise HTTPException(422, "job_id ya da url gerekli.")
    return await fill.observe_application(body.job_id, body.url, body.company, body.title, body.ats,
                                          body.evidence, body.via)


# --- Easy Apply --------------------------------------------------------------------------------

class ApprovalBody(BaseModel):
    job_id: Optional[str] = Field(default=None, max_length=128)
    url: str = Field(default="", max_length=2000)
    company: Optional[str] = Field(default=None, max_length=200)
    title: Optional[str] = Field(default=None, max_length=300)
    snapshot_hash: str = Field(min_length=8, max_length=128)


class ResultBody(BaseModel):
    snapshot_hash: str = Field(min_length=8, max_length=128)
    ok: bool
    reason: Optional[str] = Field(default=None, max_length=200)


def _ea_error(exc: ea.EasyApplyError):
    if exc.retry_after is not None:
        return JSONResponse({"detail": exc.detail, "retry_after": exc.retry_after}, status_code=exc.status,
                            headers={"Retry-After": str(exc.retry_after)})
    return JSONResponse({"detail": exc.detail}, status_code=exc.status)


@router.post("/easy-apply/approvals")
async def easy_apply_approval(body: ApprovalBody):
    if not ea.enabled():  # kapalıyken hiçbir şeyi sorgulamadan 403
        return _ea_error(ea.EasyApplyError(403, "Easy Apply modu kapalı. Ayarlardan açabilirsin."))
    job = await fill.resolve_job(body.job_id, body.url)
    company = (body.company or (job.company if job else "") or "").strip()
    title = (body.title or (job.title if job else "") or "").strip()
    job_id = job.id if job else (body.job_id or "")
    applied = bool(job) and pk.already_applied_job(job.id, job)
    company_applied = bool(company) and bool(pk.company_history(company, exclude_ref=pk.job_ref(job_id) if job_id else ""))
    try:
        return ea.create_approval(job_id, body.url, company, title, body.snapshot_hash,
                                  already_applied=applied, company_applied=company_applied)
    except ea.EasyApplyError as exc:
        return _ea_error(exc)


@router.post("/easy-apply/approvals/{approval_id}/result")
async def easy_apply_result(approval_id: str, body: ResultBody):
    try:
        row = ea.consume_approval(approval_id, body.snapshot_hash, body.ok, body.reason or "")
    except ea.EasyApplyError as exc:
        return _ea_error(exc)
    if not body.ok:
        return {"ok": False, "application_id": None, "duplicate": False}
    return await fill.observe_application(row["job_id"] or None, row["url"], row["company"], row["title"],
                                          "linkedin", "easy_apply_click", "easy_apply")


# --- URL kaydet (paylaş menüsü) ------------------------------------------------------------------

class SaveUrlBody(BaseModel):
    url: str = Field(min_length=1, max_length=2000)
    title: Optional[str] = Field(default=None, max_length=300)
    text: Optional[str] = Field(default=None, max_length=40000)


@router.post("/jobs/save-url")
async def save_url(body: SaveUrlBody, store: JobStore = Depends(get_job_store),
                   settings: Settings = Depends(get_settings)):
    from app.api.routes.jobs import _ctx_optional
    from app.jobs import save_url as su
    from app.jobs.manual import ManualJobError
    from app.jobs.service import score_posting

    from app.jobs.manual import external_id_for
    from app.jobs.models import JobPosting

    probe = JobPosting(source="shared", external_id=external_id_for(body.url.strip(), ""), url="x", title="x")
    if await store.get(probe.id):
        return {"job_id": probe.id, "created": False}
    try:
        job = await su.build_shared_job(body.url, body.title or "", body.text or "", fetch=su.fetch_page)
    except ManualJobError as exc:
        raise HTTPException(422, str(exc))
    ctx = _ctx_optional(settings)
    await store.upsert([score_posting(ctx, job) if ctx else job])
    return {"job_id": job.id, "created": True}
