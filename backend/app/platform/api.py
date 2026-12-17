"""Platform uç noktaları: ayarlar, sırlar, bildirimler, başvurular, dışa/içe aktarma."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel

from app.platform import applications as apps
from app.platform import notifications as notification_store, portability
from app.platform.secrets import get_secret_store
from app.platform.settings import DEFAULTS, all_settings, set_setting

router = APIRouter()


def _settings_view() -> dict:
    from app.campaign import config as campaign_config

    return {**all_settings(), "campaign_settings": campaign_config.effective()}


@router.get("/settings")
def read_settings():
    return _settings_view()


# Kullanıcının ayarlayabildiği sayısal ayarlar: (en az, en çok, etiket). Mail sınırının üstü Gmail'in
# kişisel hesap günlük gönderim sınırıdır; mailler arasında yine 1-2 dakika beklenir.
NUMERIC_LIMITS = {
    "daily_email_limit": (0, 500, "Günlük mail sınırı"),
    "daily_invite_limit": (0, 100, "Günlük LinkedIn daveti sınırı"),
    "ai_eval_threshold": (0, 100, "Yapay zeka değerlendirme eşiği"),
    "outreach_threshold": (0, 100, "Outreach eşiği"),
    "cv_retention_days": (1, 365, "CV saklama süresi"),
}


@router.put("/settings")
async def update_settings(body: dict[str, Any]):
    from app.platform.settings import REMOVED, get_setting

    # salt okunur ve kaldırılmış ayarlar yok sayılır
    body = {k: v for k, v in body.items() if k not in REMOVED}
    for k in body:
        if k not in DEFAULTS:
            raise HTTPException(400, f"Bilinmeyen ayar: {k}")
    raised = False
    for k, v in body.items():
        if k in NUMERIC_LIMITS:
            lo, hi, label = NUMERIC_LIMITS[k]
            if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
                raise HTTPException(400, f"{label}: {lo}-{hi} arası tam sayı olmalı.")
            if k in ("daily_email_limit", "daily_invite_limit") and v > int(get_setting(k, 0) or 0):
                raised = True
        if k == "search_schedule":
            from app.search.runs import validate_schedule
            try:
                v = validate_schedule(v)
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from None
        elif k == "campaign_settings":
            from app.campaign import config as campaign_config
            try:
                v = campaign_config.validate(v)
            except campaign_config.CampaignSettingsError as exc:
                raise HTTPException(400, str(exc)) from None
        set_setting(k, v)
    if raised:
        # Sınır artınca kullanıcının daha önce onayladığı öğeler 10 dakikalık turu beklemeden sürer.
        # Yeni onay vermez: yalnız status='approved' öğeler gönderilir.
        from app.outreach import sender
        sender.kick()
    return _settings_view()


@router.get("/activity/today")
async def activity_today():
    from app.platform import activity
    from app.search import runs

    out = activity.today()
    out["saved_waiting"] = await runs.saved_waiting()
    out["last_run"] = runs.latest()
    return out


class SecretBody(BaseModel):
    value: str


@router.get("/secrets")
def list_secrets():
    return get_secret_store().describe()


@router.put("/secrets/{name}")
def put_secret(name: str, body: SecretBody):
    if not body.value:
        raise HTTPException(400, "Değer boş olamaz.")
    get_secret_store().set(name, body.value)
    return {"name": name, "set": True}


@router.delete("/secrets/{name}")
def del_secret(name: str):
    get_secret_store().delete(name)
    return {"ok": True}


@router.get("/notifications")
def notifications(since: str | None = None, limit: int = 50):
    return notification_store.list_notifications(since, limit)


class ReadBody(BaseModel):
    ids: list[str]


@router.post("/notifications/read")
def notifications_read(body: ReadBody):
    return {"updated": notification_store.mark_read(body.ids)}


@router.get("/applications")
def applications(grouped: int = 0):
    rows = apps.list_applications()
    return apps.group_applications(rows) if grouped else rows


class StageBody(BaseModel):
    stage: str
    note: str | None = None


@router.patch("/applications/{app_id}")
def patch_application(app_id: int, body: StageBody):
    if body.stage not in apps.STAGES:
        raise HTTPException(400, f"Geçersiz aşama. Geçerliler: {', '.join(apps.STAGES)}")
    note = body.note[:1000] if body.note is not None else None
    if not apps.set_stage(app_id, body.stage, note):
        raise HTTPException(404, "Başvuru bulunamadı.")
    return next(r for r in apps.list_applications() if r["id"] == app_id)


@router.get("/export")
async def export():
    return Response(portability.build_export(), media_type="application/zip",
                    headers={"Content-Disposition": 'attachment; filename="techpark-hunter-export.zip"'})


@router.post("/import")
async def import_(file: UploadFile = File(...)):
    try:
        return portability.import_zip(await file.read())
    except ValueError as e:
        raise HTTPException(400, str(e))
