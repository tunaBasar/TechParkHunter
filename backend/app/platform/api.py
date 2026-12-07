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


@router.get("/settings")
async def read_settings():
    return all_settings()


@router.put("/settings")
async def update_settings(body: dict[str, Any]):
    for k in body:
        if k not in DEFAULTS:
            raise HTTPException(400, f"Bilinmeyen ayar: {k}")
    for k, v in body.items():
        set_setting(k, v)
    return all_settings()


class SecretBody(BaseModel):
    value: str


@router.get("/secrets")
async def list_secrets():
    return get_secret_store().describe()


@router.put("/secrets/{name}")
async def put_secret(name: str, body: SecretBody):
    if not body.value:
        raise HTTPException(400, "Değer boş olamaz.")
    get_secret_store().set(name, body.value)
    return {"name": name, "set": True}


@router.delete("/secrets/{name}")
async def del_secret(name: str):
    get_secret_store().delete(name)
    return {"ok": True}


@router.get("/push/vapid-key")
async def vapid_key():
    return {"key": push.ensure_vapid_keys()}


@router.post("/push/subscribe")
async def subscribe(sub: dict[str, Any]):
    if not sub.get("endpoint"):
        raise HTTPException(400, "Geçersiz abonelik.")
    push.save_subscription(sub)
    return {"ok": True}


@router.get("/applications")
async def applications():
    return apps.list_applications()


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
