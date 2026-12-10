from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.ai.email_template_v2 import SENDER_NAME, build_email
from app.ai.profile import load_profile
from app.ai.service import BriefService, BriefServiceError
from app.api.deps import (
    get_brief_service,
    get_db,
    get_email_service,
    get_json_store,
    get_settings,
)
from app.config import Settings
from app.email.checks import address_warnings
from app.email.history import blocked_reason, record_sent
from app.email.service import EmailService, EmailServiceError
from app.storage.db import DatabaseManager
from app.storage.json_store import JsonStore
from app.storage.models import ApplicationStatus, Company

router = APIRouter()


class CompanyIdRequest(BaseModel):
    company_id: str


class SendEmailRequest(BaseModel):
    company_id: str
    # İkisi de opsiyonel: boş bırakılırsa email_template_v2.build_email() ile
    # üretilen, CV ile birebir uyumlu şablon kullanılır (scripts/send_batch ile
    # aynı metin). Cowork gibi bir LLM aracı kişiye özel bir konu/gövde
    # ürettiyse, burada gönderip şablonun yerine geçirebilir.
    subject: Optional[str] = None
    body: Optional[str] = None
    # Şirket zaten "başvuruldu" durumundaysa ya da adrese daha önce yazıldıysa
    # gönderim reddedilir. Bilerek tekrar yazmak için true gönderin.
    force: bool = False


async def _load_company(company_id: str, db: DatabaseManager) -> Company:
    company_data = await db.get_company(company_id)
    if not company_data:
        raise HTTPException(404, "Company not found")
    return Company(**company_data)


def _outbox_dir(settings: Settings) -> Path:
    return Path(settings.DATA_DIR) / "outbox"


def _cv_path(settings: Settings) -> Path:
    return Path(settings.CV_PATH).expanduser()


def _send_block_reason(company: Company, settings: Settings) -> Optional[str]:
    if company.application_status != ApplicationStatus.NOT_APPLIED:
        return (
            f"Bu şirketin durumu '{company.application_status.value}'. "
            "Zaten başvurulmuş bir şirkete tekrar mail gönderilmez."
        )
    if company.contact_email:
        return blocked_reason(_outbox_dir(settings), company.id, company.contact_email)
    return None


@router.get("/")
async def ai_root():
    return {"message": "AI endpoint"}


@router.post("/generate-brief")
async def generate_brief(
    request: CompanyIdRequest,
    db: DatabaseManager = Depends(get_db),
    brief_service: BriefService = Depends(get_brief_service),
):
    company = await _load_company(request.company_id, db)
    try:
        result = brief_service.generate_brief(company)
    except BriefServiceError as exc:
        raise HTTPException(500, str(exc)) from exc
    return result


def _legacy_template_owner_only() -> None:
    """v2 şirket maili şablonu ilk hesabın kişisel metnidir; başka kullanıcıya açılmaz."""
    from app.platform.tenancy import current_user_id

    if current_user_id() != 1:
        raise HTTPException(409, "Bu hazır mail şablonu yalnızca ilk hesap için. Onay kuyruğundaki "
                                 "yapay zeka taslaklarını kullan.")


@router.get("/profile")
async def get_profile():
    return load_profile()


@router.get("/brief/{company_id}")
async def get_brief(
    company_id: str,
    brief_service: BriefService = Depends(get_brief_service),
):
    brief_markdown = brief_service.load_brief(company_id)
    if brief_markdown is None:
        raise HTTPException(404, "Brief not found")
    return {"brief_markdown": brief_markdown}


@router.get("/email-preview/{company_id}")
async def email_preview(
    company_id: str,
    db: DatabaseManager = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """Gönderilecek maili göndermeden gösterir (arayüzdeki onay penceresi için)."""
    _legacy_template_owner_only()
    company = await _load_company(company_id, db)
    subject, body = build_email(company)
    cv = _cv_path(settings)
    return {
        "to": company.contact_email,
        "subject": subject,
        "body": body,
        "attachment": settings.CV_ATTACHMENT_NAME if cv.exists() else None,
        "cv_found": cv.exists(),
        "blocked_reason": _send_block_reason(company, settings),
        # Engellemez ama göndermeden önce bakılmalı (örn. tema şablonundan
        # kalma support@... adresi). send_batch bunları otomatik atlar.
        "warnings": address_warnings(
            company.contact_email or "", company.name, company.website
        )
        if company.contact_email
        else [],
    }


@router.post("/send-email")
async def send_email(
    request: SendEmailRequest,
    db: DatabaseManager = Depends(get_db),
    json_store: JsonStore = Depends(get_json_store),
    email_service: EmailService = Depends(get_email_service),
    settings: Settings = Depends(get_settings),
):
    _legacy_template_owner_only()
    company = await _load_company(request.company_id, db)

    if not company.contact_email:
        raise HTTPException(
            400,
            "Bu şirketin kayıtlı bir iletişim e-postası yok. "
            "Önce 'İletişim E-postası Bul' özelliğini deneyin.",
        )

    if not email_service.is_configured:
        raise HTTPException(
            400,
            "Gmail gönderimi yapılandırılmamış. .env dosyasında GMAIL_ADDRESS "
            "ve GMAIL_APP_PASSWORD ayarlarını doldurun.",
        )

    reason = _send_block_reason(company, settings)
    if reason and not request.force:
        raise HTTPException(409, reason)

    cv = _cv_path(settings)
    if not cv.exists():
        raise HTTPException(
            400,
            f"CV dosyası bulunamadı: {cv}. .env içindeki CV_PATH ayarını kontrol edin.",
        )

    # subject/body verilmişse (örn. Cowork'ün ürettiği kişiye özel metin)
    # onu kullan; verilmemişse CV ile uyumlu v2 şablonuna düş.
    if request.subject is not None or request.body is not None:
        if not request.subject or not request.body:
            raise HTTPException(
                400,
                "Özel bir e-posta göndermek için hem 'subject' hem 'body' "
                "birlikte verilmelidir.",
            )
        subject, body = request.subject, request.body
        used_custom_content = True
    else:
        subject, body = build_email(company)
        used_custom_content = False

    try:
        await email_service.send_email(
            company.contact_email,
            subject,
            body,
            attachments=[(cv.read_bytes(), settings.CV_ATTACHMENT_NAME)],
            from_name=SENDER_NAME,
        )
    except EmailServiceError as exc:
        raise HTTPException(502, str(exc)) from exc

    sent_at = datetime.now(timezone.utc).isoformat()
    record_sent(
        _outbox_dir(settings),
        {
            "id": company.id,
            "source": company.source,
            "name": company.name,
            "to": company.contact_email,
            "subject": subject,
            "body": body,
            "sent_at": sent_at,
            "via": "ui",
        },
    )

    note = f"[{datetime.now():%d.%m.%Y}] Arayüzden başvuru maili gönderildi (CV ekli)"
    notes = " | ".join(n for n in ((company.notes or "").strip(), note) if n)
    fields = {"application_status": ApplicationStatus.APPLIED.value, "notes": notes}
    await db.update_fields(company.id, fields)
    if company.source:
        json_store.update_company(
            company.source,
            company.id,
            {"application_status": ApplicationStatus.APPLIED, "notes": notes},
        )

    return {
        "success": True,
        "sent_to": company.contact_email,
        "subject": subject,
        "used_custom_content": used_custom_content,
        "application_status": ApplicationStatus.APPLIED.value,
        "notes": notes,
    }


@router.post("/stop")
async def stop_ai():
    """Bu kullanıcının süren toplu değerlendirmesini ve arama çalışmasını durdurur. O an çalışan
    sağlayıcı çağrısı kesilir (CLI alt süreci sonlandırılır). Yanıt: {stopped, what}."""
    from app.apply import batches
    from app.search import runs

    out = runs.stop_user()
    if batches.stop_user():  # süren toplu başvurunun paket üretimi de kesilir
        out = {"stopped": True, "what": [*out.get("what", []), "batch"]}
    from app.apply import packets

    if packets.stop_cover_letters():  # "Ön yazı yaz" üretimi de kesilir
        out = {"stopped": True, "what": [*out.get("what", []), "cover_letter"]}
    return out
