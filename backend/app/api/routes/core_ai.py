"""core-ai uç noktaları: sağlayıcılar, görev ataması, Arama Profili, Hayat
Belgesi ve ilan değerlendirmesi. Hiçbir yanıt sır değeri içermez."""

from __future__ import annotations

import logging
from typing import Any, Literal, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

from app.ai.providers.base import ProviderError, ProviderLimited, ProviderNotConfigured
from app.ai.providers.registry import get_registry
from app.api.deps import get_job_store
from app.jobs.models import JobStore

logger = logging.getLogger(__name__)

providers_router = APIRouter()
profile_router = APIRouter()
knowledge_router = APIRouter()
evaluate_router = APIRouter()


def include(app) -> None:
    """main.py'ye tek satırla eklenir."""
    app.include_router(providers_router, prefix="/api/ai", tags=["ai"])
    app.include_router(profile_router, prefix="/api/profile", tags=["profile"])
    app.include_router(knowledge_router, prefix="/api/knowledge", tags=["knowledge"])
    app.include_router(evaluate_router, prefix="/api/jobs", tags=["jobs"])


def init() -> None:
    """core-ai tablolarını oluşturur (lifespan'den çağrılır)."""
    from app.ai import search_profile
    from app.ai.providers import registry
    from app.knowledge import store

    registry.init()
    search_profile.init()
    store.init()

    from app.ai import portability

    portability.register()
    # Değerlendirme zamanlanmış çalışmaz; yalnız arama çalışması (app/search/runs.py) ve uçlar çağırır.


def _ai_error(exc: Exception) -> HTTPException:
    if isinstance(exc, (ProviderNotConfigured, ProviderLimited)):
        return HTTPException(409, str(exc))
    return HTTPException(502, f"Yapay zeka sağlayıcısı hata verdi: {exc}")


# --- Sağlayıcılar ------------------------------------------------------------

class ProviderCreate(BaseModel):
    type: Literal["anthropic", "openai", "gemini"]
    mode: Literal["api_key", "cli"]
    label: str = ""
    secret: Optional[str] = Field(default=None, repr=False)
    model: Optional[str] = None


@providers_router.get("/providers")
async def list_providers():
    return get_registry().list()


@providers_router.post("/providers", status_code=201)
async def add_provider(body: ProviderCreate):
    try:
        return get_registry().add(body.type, body.mode, body.label, body.secret, body.model)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None


@providers_router.post("/providers/{provider_id}/test")
async def test_provider(provider_id: str):
    reg = get_registry()
    if not reg.get(provider_id):
        raise HTTPException(404, "Sağlayıcı bulunamadı")
    result = await reg.test(provider_id)
    return {**result, "status": "ok" if result["ok"] else "error"}


@providers_router.delete("/providers/{provider_id}")
async def delete_provider(provider_id: str):
    if not get_registry().delete(provider_id):
        raise HTTPException(404, "Sağlayıcı bulunamadı")
    return {"ok": True}


@providers_router.get("/routing")
async def get_routing():
    return get_registry().routing_view()


@providers_router.put("/routing")
async def put_routing(body: dict[str, Any]):
    """Gövde: {görev: provider_id|null} ve isteğe bağlı "models": {görev: model|null},
    "thinking": {görev: off|low|medium|high|null}. GET yanıtı olduğu gibi geri gönderilebilir."""
    body = dict(body)
    models = body.pop("models", None)
    thinking = body.pop("thinking", None)
    for name, val in (("models", models), ("thinking", thinking)):
        if val is not None and not isinstance(val, dict):
            raise HTTPException(400, f"{name} bir nesne olmalı")
    try:
        get_registry().set_routing(body, models, thinking)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    return get_registry().routing_view()


@providers_router.get("/recommendations")
async def get_recommendations():
    """Sağlayıcı başına görev bazlı model + düşünme önerileri (tavsiye, dayatma değil)."""
    from app.ai.providers.presets import catalog

    return catalog()


class PresetBody(BaseModel):
    provider_id: str
    tasks: Optional[list[str]] = None


@providers_router.post("/routing/preset")
async def apply_routing_preset(body: PresetBody):
    try:
        return get_registry().apply_preset(body.provider_id, body.tasks)
    except LookupError:
        raise HTTPException(404, "Sağlayıcı bulunamadı") from None
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None


# --- Arama Profili -------------------------------------------------------------

class ProfileBody(BaseModel):
    text: str


@profile_router.get("/prompt")
async def get_prompt():
    from app.ai.search_profile import get_profile

    return get_profile()


@profile_router.put("/prompt")
async def put_prompt(body: ProfileBody):
    from app.ai.search_profile import set_profile

    try:
        return set_profile(body.text)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None


# --- Hayat Belgesi -------------------------------------------------------------

@knowledge_router.get("/docs")
async def list_docs():
    from app.knowledge.store import list_documents

    return list_documents()


@knowledge_router.post("/docs", status_code=201)
async def upload_doc(file: UploadFile = File(...)):
    from app.knowledge.store import MAX_BYTES, KnowledgeError, add_document

    data = await file.read(MAX_BYTES + 1)
    try:
        return add_document(file.filename or "belge.txt", data)
    except KnowledgeError as exc:
        raise HTTPException(400, str(exc)) from None


@knowledge_router.delete("/docs/{doc_id}")
async def delete_doc(doc_id: int):
    from app.knowledge.store import delete_document

    if not delete_document(doc_id):
        raise HTTPException(404, "Belge bulunamadı")
    return {"ok": True}


_enrich_states: dict = {}  # kullanıcı başına {"running", "last"}


def _enrich_state_for() -> dict:
    from app.platform.tenancy import current_user_id

    return _enrich_states.setdefault(current_user_id(), {"running": False, "last": None})


async def _run_enrich() -> None:
    from app.knowledge.enrich import run_enrichment

    _enrich_state = _enrich_state_for()

    try:
        _enrich_state["last"] = await run_enrichment()
    except ProviderError as exc:
        _enrich_state["last"] = {"error": str(exc)}
    except Exception:
        logger.exception("Zenginleştirme başarısız")
        _enrich_state["last"] = {"error": "Zenginleştirme başarısız oldu"}
    finally:
        _enrich_state["running"] = False


@knowledge_router.post("/enrich", status_code=202)
async def enrich(background: BackgroundTasks):
    # Atama yoksa arka plana atmadan hemen bildir.
    try:
        get_registry().for_task("enrich")
    except ProviderNotConfigured as exc:
        raise _ai_error(exc) from None
    _enrich_state = _enrich_state_for()
    if _enrich_state["running"]:
        return {"started": False, "running": True}
    _enrich_state["running"] = True
    background.add_task(_run_enrich)
    return {"started": True}


@knowledge_router.get("/enrich")
async def enrich_status():
    return dict(_enrich_state_for())


@knowledge_router.get("/suggestions")
async def list_suggestions(status: Optional[str] = None):
    from app.knowledge.store import list_suggestions as ls

    return ls(status)


@knowledge_router.post("/suggestions/{sid}/{action}")
async def decide(sid: int, action: Literal["accept", "reject"]):
    from app.knowledge.store import KnowledgeError, decide_suggestion

    try:
        return decide_suggestion(sid, action == "accept")
    except KnowledgeError as exc:
        raise HTTPException(404 if "bulunamadı" in str(exc) else 409, str(exc)) from None


# --- Değerlendirme -------------------------------------------------------------

class BatchEvaluate(BaseModel):
    force: bool = False
    # outdated=true: eski yöntemle puanlanmış açık ilanları yeniden puanla (varsayılan 30, üst 100).
    outdated: bool = False
    limit: Optional[int] = Field(default=None, ge=1, le=500)


@evaluate_router.post("/evaluate")
async def evaluate_batch(body: BatchEvaluate = BatchEvaluate(),
                         store: JobStore = Depends(get_job_store)):
    from app.ai.evaluate import evaluate_outdated, evaluate_pending

    try:
        if body.outdated:
            return await evaluate_outdated(store, limit=min(body.limit or 30, 100))
        return await evaluate_pending(store, force=body.force, limit=body.limit or 50)
    except ProviderError as exc:
        raise _ai_error(exc) from None


@evaluate_router.post("/{job_id}/evaluate")
async def evaluate_one(job_id: str, store: JobStore = Depends(get_job_store)):
    from app.ai.evaluate import evaluate_job

    job = await store.get(job_id)
    if not job:
        raise HTTPException(404, "İlan bulunamadı")
    try:
        result = await evaluate_job(job, store)
    except ProviderError as exc:
        raise _ai_error(exc) from None
    return {"job_id": job_id, "ai_eval": result}
