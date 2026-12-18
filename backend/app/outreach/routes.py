"""Onay kuyruğu ve outreach uç noktaları (docs/api_contract.md)."""

from __future__ import annotations

import logging
import re
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.outreach import drafts, inbox, sender, store

log = logging.getLogger(__name__)
router = APIRouter()
EMAIL_OK = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _public(item: dict, comps: dict | None = None) -> dict:
    from app.campaign import companies

    out = {k: v for k, v in item.items() if k not in ("dedupe_key", "prev_body")}
    out["to"] = item["to"]
    out["attachment_name"] = item["attachment"].rsplit("/", 1)[-1] if item["attachment"] else ""
    if comps is None:
        comps = companies.status_map([item.get("tk_company_id")])
    out["unverified_site"] = companies.recipient_unverified(item, comps.get(str(item.get("tk_company_id") or "")))
    return out


@router.get("/queue")
async def list_queue(type: Optional[str] = None, status: Optional[str] = None,
                     campaign: Optional[bool] = None):
    if type and type not in store.TYPES:
        raise HTTPException(400, "Geçersiz tür.")
    statuses = None if status == "all" else tuple(status.split(",")) if status else store.PENDING
    from app.campaign import companies

    items = store.list_items(type, statuses, campaign=campaign)
    comps = companies.status_map(i.get("tk_company_id") for i in items)
    return [_public(i, comps) for i in items]


@router.get("/queue/progress")
async def queue_progress():
    return sender.progress()


@router.post("/queue/retry-now")
async def queue_retry_now():
    """Kullanıcının düğmesi: Gmail'e ulaşılamadığı için bekleyen onaylı mailleri hemen yeniden dener."""
    sender.retry_now()
    return sender.progress()


class ApproveBody(BaseModel):
    ids: list[int]


def validate_for_approval(item: dict) -> str | None:
    from app.config import settings
    from pathlib import Path
    from app.campaign import companies
    from app.email.history import blocked_reason
    if item["type"] == "email":
        if not EMAIL_OK.match(item["to_addr"] or ""):
            return "Geçerli bir alıcı adresi yok."
        if item.get("tk_company_id") and companies.recipient_unverified(
                item, companies.status_map([item["tk_company_id"]]).get(str(item["tk_company_id"]))):
            return companies.UNVERIFIED_REJECT
        if not item["subject"].strip() or not item["body"].strip():
            return "Konu ve metin boş olamaz."
        why = blocked_reason(Path(settings.DATA_DIR) / "outbox",
                             item["tk_company_id"] or f"outreach:{item['company_key']}", item["to_addr"])
        if why:
            return why
        if item["attachment"] and not Path(item["attachment"]).exists():
            return "Eklenecek CV dosyası bulunamadı."
    elif item["type"] == "linkedin_invite":
        from app.live.sites import INVITES_OFF, linkedin_server_enabled

        if not linkedin_server_enabled():
            return INVITES_OFF
        if not item["profile_url"]:
            return "Profil bağlantısı yok."
        if len(item["body"]) > drafts.NOTE_LIMIT:
            return f"Not {drafts.NOTE_LIMIT} karakteri aşıyor."
        if not item["body"].strip() and not item["without_note"]:
            return "Not boş; 'Notsuz gönder' seçeneğini açın."
    else:
        return "Bu tür henüz gönderilemez."
    return None


@router.post("/queue/approve")
async def approve(body: ApproveBody):
    """Taslakları onaylar ve arka planda sırayla (limitli, aralıklı) göndermeye başlar."""
    queued, rejected = [], []
    if not any(i["status"] in ("approved", "sending") for i in store.list_items()):
        store.set_state("batch_started_at", store.now_iso())
    for iid in dict.fromkeys(body.ids):
        item = store.get(iid)
        if item is None:
            rejected.append({"id": iid, "reason": "Öğe bulunamadı."})
        elif item["status"] not in ("draft", "failed"):
            rejected.append({"id": iid, "reason": f"Durumu '{item['status']}', onaylanamaz."})
        elif why := validate_for_approval(item):
            rejected.append({"id": iid, "reason": why})
        elif store.transition(iid, item["status"], "approved", extra={"approved_at": store.now_iso(), "error": ""}):
            queued.append(iid)
    if queued:
        sender.kick()
    return {"queued": len(queued), "ids": queued, "rejected": rejected, "progress": sender.progress()}


class PatchBody(BaseModel):
    subject: Optional[str] = None
    body: Optional[str] = None
    to_addr: Optional[str] = None
    without_note: Optional[bool] = None
    status: Optional[str] = None  # yalnızca "draft": onaylıyı geri çek


class HumanizeSettingsBody(BaseModel):
    prompt: Optional[str] = None  # "" : varsayılana dön
    auto: Optional[bool] = None


class AcceptBody(BaseModel):
    body: str
    original: str


@router.get("/humanize/settings")
async def humanize_settings():
    from app.ai import humanize

    return humanize.settings_view()


@router.put("/humanize/settings")
async def put_humanize_settings(data: HumanizeSettingsBody):
    from app.ai import humanize

    try:
        return humanize.save_settings(prompt=data.prompt, auto=data.auto)
    except humanize.HumanizeError as exc:
        raise HTTPException(400, str(exc)) from None


@router.post("/queue/{item_id}/humanize")
async def humanize_item(item_id: int):
    """Önizleme: taslağı kullanıcının sağlayıcısıyla humanize eder. Hiçbir şey yazmaz, göndermez."""
    from app.ai import humanize
    from app.ai.providers.base import ProviderError, ProviderLimited, ProviderNotConfigured

    item = store.get(item_id)
    if not item:
        raise HTTPException(404, "Taslak bulunamadı.")
    if item["type"] != "email":
        raise HTTPException(409, "Yalnız e-posta taslakları humanize edilir.")
    if item["status"] not in ("draft", "failed"):
        raise HTTPException(409, "Yalnızca taslaklar düzenlenebilir.")
    try:
        res = await humanize.humanize_item(item)
    except humanize.HumanizeError as exc:
        raise HTTPException(409, str(exc)) from None
    except ProviderNotConfigured as exc:
        raise HTTPException(409, str(exc).strip()
                            or "Yazım için yapay zeka sağlayıcısı atanmamış (Ben > Sağlayıcılar).") from None
    except ProviderLimited:
        raise
    except ProviderError as exc:
        raise HTTPException(502, f"Yapay zeka sağlayıcısı hata verdi: {exc}") from None
    return {"ok": True, "id": item_id, **res}


@router.post("/queue/{item_id}/humanize/accept")
async def accept_humanized(item_id: int, data: AcceptBody):
    """Kullanıcının kabul ettiği metni taslağa yazar; önceki gövde Geri al için saklanır."""
    import asyncio

    from app.ai import humanize

    try:
        item = await asyncio.to_thread(humanize.accept, item_id, data.body, data.original)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from None
    except humanize.HumanizeError as exc:
        raise HTTPException(409, str(exc)) from None
    return _public(item)


@router.post("/queue/{item_id}/revert")
async def revert_item(item_id: int):
    """Humanize öncesi gövdeye döner."""
    import asyncio

    from app.ai import humanize

    try:
        item = await asyncio.to_thread(humanize.revert, item_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from None
    except humanize.HumanizeError as exc:
        raise HTTPException(409, str(exc)) from None
    return _public(item)


@router.patch("/queue/{item_id}")
async def patch_item(item_id: int, data: PatchBody):
    item = store.get(item_id)
    if not item:
        raise HTTPException(404, "Taslak bulunamadı.")
    fields = data.model_dump(exclude_none=True)
    new_status = fields.pop("status", None)
    if new_status:
        if new_status != "draft" or not store.transition(item_id, "approved", "draft", extra={"approved_at": ""}):
            raise HTTPException(409, "Yalnızca onaylı ve henüz gönderilmemiş öğe taslağa geri alınabilir.")
        item = store.get(item_id)
    if fields:
        if item["status"] not in ("draft", "failed"):
            raise HTTPException(409, "Yalnızca taslaklar düzenlenebilir.")
        if "body" in fields and item["type"] == "linkedin_invite" and len(fields["body"]) > drafts.NOTE_LIMIT:
            raise HTTPException(400, f"Not en fazla {drafts.NOTE_LIMIT} karakter olabilir.")
        if "to_addr" in fields:
            if item["type"] != "email" or not EMAIL_OK.match(fields["to_addr"]):
                raise HTTPException(400, "Geçerli bir adres girin.")
            fields["to_addr"] = fields["to_addr"].strip().lower()
        if item["type"] == "linkedin_invite" and "body" in fields and fields["body"].strip():
            fields.setdefault("without_note", False)
        store.update(item_id, fields)
        if "body" in fields:
            # Uyarı eski metne ait kalmasın: kampanya taslağının incelemesi yeni metne göre yenilenir.
            try:
                import asyncio

                from app.campaign import prepare

                await asyncio.to_thread(prepare.recheck_draft, item_id)
            except Exception:  # noqa: BLE001  düzenleme kaydı uyarı hesabına bağlı değil
                log.exception("Taslak yeniden incelenemedi")
    return _public(store.get(item_id))


@router.delete("/queue/{item_id}")
async def delete_item(item_id: int):
    item = store.get(item_id)
    if not item:
        raise HTTPException(404, "Taslak bulunamadı.")
    if item["status"] in ("sending", "sent", "replied", "bounced"):
        raise HTTPException(409, "Gönderilmiş ya da gönderilmekte olan öğe silinemez.")
    store.delete(item_id)
    return {"ok": True}


@router.post("/queue/linkedin/resume")
async def resume_linkedin():
    sender.clear_linkedin_pause()
    store.set_state("linkedin_login_wall", None)
    sender.kick()
    return {"ok": True}


class OutreachBody(BaseModel):
    force: bool = False
    ensure_packet: bool = False


@router.post("/jobs/{job_id}/outreach")
async def draft_outreach(job_id: str, body: OutreachBody | None = None):
    """İlan için İK bulur ve taslak üretir (onay kuyruğuna düşer, gönderilmez)."""
    from app.ai.providers.base import ProviderError, ProviderLimited, ProviderNotConfigured
    from app.api.deps import get_job_store
    body = body or OutreachBody()
    job = await get_job_store().get(job_id)
    if not job:
        raise HTTPException(404, "İlan bulunamadı.")
    try:
        res = await drafts.draft_for_job(job, ensure_packet=body.ensure_packet, force=body.force)
    except ProviderNotConfigured:
        raise HTTPException(409, "outreach görevi için yapay zeka sağlayıcısı atanmamış.")
    except ProviderLimited as exc:
        raise HTTPException(409, str(exc))
    except ProviderError as exc:
        raise HTTPException(502, f"Yapay zeka hatası: {exc}")
    store.set_state(f"drafted:{job_id}", store.now_iso())
    return res


@router.get("/jobs/{job_id}/outreach")
async def job_outreach(job_id: str):
    return {"contacts": store.load_contacts(job_id),
            "items": [_public(i) for i in store.list_items(job_id=job_id)]}


@router.get("/outreach/inbox")
async def inbox_state():
    return inbox.inbox_status()


@router.post("/outreach/inbox/check")
async def inbox_check():
    return await inbox.check_inbox()


# ---- kurulum ----

async def _scheduled_send():
    # Arka planda başlar; uzun gönderim turu zamanlayıcının diğer işlerini (gelen kutusu, arama) bekletmez.
    if sender.retry_due():
        sender.kick()


async def _scheduled_inbox():
    from app.alerts.reader import gmail_credentials
    if all(gmail_credentials()):
        await inbox.check_inbox()


def init() -> None:
    from app.platform import scheduler
    store.init()
    # Gönderilirken kapanmış öğeler (süreç yeniden başladı): tekrar göndermemek için 'failed'e al.
    for it in store.list_items(statuses=("sending",)):
        store.transition(it["id"], "sending", "failed", extra={"error": "Gönderim yarıda kesildi; gönderilip gönderilmediğini kontrol edin."})
    # Taslak üretimi (yapay zeka) zamanlanmış çalışmaz; kullanıcı istediğinde uçtan başlatılır.
    # Dakikada bir bakılır; onaylı öğe yoksa, sınır dolduysa ya da yeniden deneme zamanı gelmediyse iş yapmaz.
    scheduler.register_job("outreach_send", _scheduled_send, interval=60)
    scheduler.register_job("outreach_inbox", _scheduled_inbox, interval=900)
