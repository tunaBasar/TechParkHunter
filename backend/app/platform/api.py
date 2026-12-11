"""Platform uç noktaları: ayarlar, sırlar, push, başvurular, dışa/içe aktarma."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel

from app.platform import applications as apps
from app.platform import portability, push
from app.platform.auth import require_admin
from app.platform.secrets import get_secret_store, get_shared_secret_store
from app.platform.settings import DEFAULTS, all_settings, get_setting, set_setting

router = APIRouter()


def _settings_view() -> dict:
    from app.apply import easy_apply as ea

    from app.campaign import config as campaign_config

    return {**all_settings(), "easy_apply_remaining_today": ea.status()["remaining_today"],
            "campaign_settings": campaign_config.effective()}


@router.get("/settings")
def read_settings():
    return _settings_view()


@router.put("/settings")
def update_settings(body: dict[str, Any]):
    from app.platform.settings import REMOVED

    # salt okunur ve kaldırılmış ayarlar yok sayılır
    body = {k: v for k, v in body.items() if k != "easy_apply_remaining_today" and k not in REMOVED}
    for k in body:
        if k not in DEFAULTS:
            raise HTTPException(400, f"Bilinmeyen ayar: {k}")
    from app.apply import easy_apply as ea

    for k, v in body.items():
        if k == "easy_apply_enabled":
            v = v is True
        elif k == "easy_apply_daily_limit":
            v = ea.clamp_daily(v)
        elif k == "search_schedule":
            from app.search.runs import validate_schedule
            try:
                v = validate_schedule(v)
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from None
        elif k == "app_variant":
            if v not in ("standard", "notify"):
                raise HTTPException(400, "app_variant standard veya notify olmalı.")
        elif k == "batch_auto_submit":
            if not isinstance(v, bool):
                raise HTTPException(400, "batch_auto_submit true ya da false olmalı.")
        elif k == "easy_apply_min_interval_sec":
            v = ea.clamp_interval(v)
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


class DeviceBody(BaseModel):
    token: str
    platform: Literal["android", "ios"]
    app_version: str = ""


@router.post("/push/devices")
def push_device_add(body: DeviceBody):
    if not body.token.strip():
        raise HTTPException(400, "Token boş olamaz.")
    push.save_device(body.token.strip(), body.platform, body.app_version)
    return {"ok": True}


@router.delete("/push/devices/{token:path}")
def push_device_del(token: str):
    push.delete_device(token)
    return {"ok": True}


@router.put("/push/fcm")
def push_fcm_put(body: dict[str, Any], request: Request):
    require_admin(request)  # sunucu düzeyi sır: yalnızca yönetici
    try:
        info = push.validate_service_account(body)
    except ValueError as e:
        raise HTTPException(400, f"Geçersiz hizmet hesabı: {e}")
    get_shared_secret_store().set(push.FCM_SECRET, json.dumps(info))
    return {"ok": True, "fcm_configured": True, "fcm_project_id": info["project_id"]}


@router.delete("/push/fcm")
def push_fcm_del(request: Request):
    require_admin(request)
    get_shared_secret_store().delete(push.FCM_SECRET)
    return {"ok": True}


@router.get("/push/status")
def push_status():
    return {"web_push": True, **push.fcm_status(), "devices": push.list_devices()}


@router.get("/notifications")
def notifications(since: str | None = None, limit: int = 50):
    return push.list_notifications(since, limit)


class ReadBody(BaseModel):
    ids: list[str]


@router.post("/notifications/read")
def notifications_read(body: ReadBody):
    return {"updated": push.mark_read(body.ids)}


@router.get("/app/version")
async def app_version(request: Request, variant: str | None = None):
    from app.config import settings

    p = Path(settings.APK_DIR) / "latest.json"
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(d, dict) or not d.get("version"):
            raise ValueError
    except (OSError, ValueError):
        return {"version": None}
    base = (getattr(settings, "MCP_PUBLIC_URL", "") or "").rstrip("/")
    if not base:
        proto = request.headers.get("x-forwarded-proto") or request.url.scheme
        host = request.headers.get("x-forwarded-host") or request.headers.get("host")
        base = f"{proto}://{host}" if host else str(request.base_url).rstrip("/")

    def absolute(u):
        return base + u if isinstance(u, str) and u.startswith("/") else u

    if variant is not None and variant not in ("standard", "notify"):
        raise HTTPException(400, "variant standard veya notify olmalı.")
    if variant is None:
        variant = get_setting("app_variant", "standard")
    nb = d.get("notify") if isinstance(d.get("notify"), dict) else None
    notify_url = (nb.get("apk_url") if nb else None) or d.get("apk_url_notify") or None
    if variant == "notify" and nb and nb.get("version"):
        version, apk, notes = str(nb["version"]), nb.get("apk_url", "") or "", nb.get("notes", "")
        out_variant = "notify"
    else:
        version, apk, notes = str(d["version"]), d.get("apk_url", "") or "", d.get("notes", "")
        out_variant = "standard"
    return {"version": version, "apk_url": absolute(apk), "apk_url_notify": absolute(notify_url),
            "notes": notes, "published_at": d.get("published_at", ""), "variant": out_variant}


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
