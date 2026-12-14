"""Asistan uçları: /api/assistant/... Mesaj başına tek sağlayıcı çağrısı, yalnız kullanıcı gönderince."""

from __future__ import annotations

import asyncio
import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.ai.providers.base import ProviderError, ProviderLimited, ProviderNotConfigured
from app.api.deps import get_job_store
from app.assistant import context, store
from app.jobs.models import JobStore

log = logging.getLogger(__name__)
router = APIRouter()

TEXT_MAX = 4000
HISTORY = 12
MAX_TOKENS = 1500

SYSTEM = """Sen kullanıcının iş arama asistanısın. Uygulama içinde sohbet ediyorsun.
- Türkçe cevap ver; kullanıcı başka bir dilde yazarsa o dilde cevap ver.
- Kısa ve somut ol. Yalnız aşağıdaki BAĞLAM, Hayat Belgesi ve Arama Profilindeki olguları kullan; bilmediğin şeyi bilmediğini söyle.
- Başvuru ya da e-posta GÖNDEREMEZSİN. Gönderilecek bir metin istenirse yalnız taslak ver, gönderimi kullanıcı yapar.
- "Başvurayım mı" sorusunda cevaba Evet, Hayır ya da Belki ile başla, sonra 2-3 kısa gerekçe yaz.
- Form sorularına cevapta Hayat Belgesinde olmayan hiçbir olgu yazma.
- Parola, TC kimlik numarası, API anahtarı gibi bilgileri isteme ve yazma."""


class MessageIn(BaseModel):
    thread_id: Optional[str] = None
    job_id: Optional[str] = None
    text: str = ""


def _prompt(ctx: str, history: list[dict], text: str) -> str:
    convo = "\n\n".join(f"{'KULLANICI' if m['role'] == 'user' else 'ASİSTAN'}: {m['text']}" for m in history)
    parts = ["BAĞLAM:\n" + (ctx or "(yok)")]
    if convo:
        parts.append("ÖNCEKİ KONUŞMA:\n" + convo)
    parts.append("KULLANICININ YENİ MESAJI:\n" + text)
    return "\n\n---\n\n".join(parts)


@router.post("/messages")
async def post_message(body: MessageIn, jobs: JobStore = Depends(get_job_store)):
    text = (body.text or "").strip()
    if not text:
        raise HTTPException(400, "Mesaj boş olamaz.")
    if len(text) > TEXT_MAX:
        raise HTTPException(400, f"Mesaj en fazla {TEXT_MAX} karakter olabilir.")
    thread = None
    if body.thread_id:
        thread = store.get_thread(body.thread_id)
        if not thread:
            raise HTTPException(404, "Sohbet bulunamadı.")
    job_id = body.job_id or (thread or {}).get("job_id")
    job = await jobs.get(job_id) if job_id else None
    if job_id and job is None and body.job_id:
        raise HTTPException(404, "İlan bulunamadı.")
    if job is not None and jobs.is_hidden(job):
        job = None  # kaynağı kapalı ilan asistan bağlamına girmez
    # Yeni mesajla birlikte son HISTORY mesaj gönderilir.
    history = store.messages(thread["id"], last=HISTORY - 1) if thread else []
    from app.ai.router import run_task

    try:
        reply = await run_task("assistant", SYSTEM, _prompt(context.build_context(job), history, text),
                               knowledge_query=text, max_tokens=MAX_TOKENS)
    except (ProviderNotConfigured, ProviderLimited) as exc:
        raise HTTPException(409, str(exc)) from None
    except ProviderError as exc:
        raise HTTPException(502, f"Yapay zeka sağlayıcısı hata verdi: {exc}") from None
    reply = str(reply or "").strip() or "Cevap üretilemedi."
    def _persist(thread):
        if thread is None:
            thread = store.create_thread(text, job_id)
        elif body.job_id and body.job_id != thread.get("job_id"):
            store.set_job(thread["id"], body.job_id)
        store.add_message(thread["id"], "user", text)
        return thread, store.add_message(thread["id"], "assistant", reply)

    # iş parçacığında: bloklayan yazım olay döngüsünü tutup aiosqlite işlemiyle kilitlenmesin
    thread, msg = await asyncio.to_thread(_persist, thread)
    return {"thread_id": thread["id"], "message": msg}


@router.get("/threads")
async def list_threads():
    return store.list_threads()


@router.get("/threads/{thread_id}")
async def get_thread(thread_id: str):
    t = store.get_thread(thread_id)
    if not t:
        raise HTTPException(404, "Sohbet bulunamadı.")
    return {**t, "messages": store.messages(thread_id)}


@router.delete("/threads/{thread_id}")
async def delete_thread(thread_id: str):
    if not store.delete_thread(thread_id):
        raise HTTPException(404, "Sohbet bulunamadı.")
    return {"ok": True}
