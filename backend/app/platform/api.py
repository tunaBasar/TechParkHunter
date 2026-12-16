"""Platform uç noktaları: ayarlar, sırlar, push, başvurular, dışa/içe aktarma."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel

from app.platform import applications as apps
from app.platform import portability, push
from app.platform.secrets import get_secret_store
from app.platform.settings import DEFAULTS, all_settings, set_setting

router = APIRouter()


def _settings_view() -> dict:
    from app.campaign import config as campaign_config

    return {**all_settings(), "campaign_settings": campaign_config.effective()}


@router.get("/settings")
def read_settings():
    return _settings_view()


@router.put("/settings")
def update_settings(body: dict[str, Any]):
    from app.platform.settings import REMOVED

    # salt okunur ve kaldırılmış ayarlar yok sayılır
    body = {k: v for k, v in body.items() if k not in REMOVED}
    for k in body:
        if k not in DEFAULTS:
            raise HTTPException(400, f"Bilinmeyen ayar: {k}")
    for k, v in body.items():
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


@router.get("/push/vapid-key")
def vapid_key():
    return {"key": push.ensure_vapid_keys()}


@router.post("/push/subscribe")
def subscribe(sub: dict[str, Any]):
    if not sub.get("endpoint"):
        raise HTTPException(400, "Geçersiz abonelik.")
    push.save_subscription(sub)
    return {"ok": True}


@router.get("/push/status")
def push_status():
    return {"web_push": True}


@router.get("/notifications")
def notifications(since: str | None = None, limit: int = 50):
    return push.list_notifications(since, limit)


class ReadBody(BaseModel):
    ids: list[str]


@router.post("/notifications/read")
def notifications_read(body: ReadBody):
    return {"updated": push.mark_read(body.ids)}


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
