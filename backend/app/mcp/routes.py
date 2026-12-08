"""Arayüz için MCP yönetim uçları (/api/mcp, platform girişi gerekir)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.mcp import server, store
from app.mcp.tools import ALLOWED_TOOLS

router = APIRouter()


@router.get("/info")
async def info():
    base = server.public_url()
    from app.config import settings
    return {
        "url": f"{base}{server.MCP_PATH}",
        "configured": bool(getattr(settings, "MCP_PUBLIC_URL", "")),
        "https": base.startswith("https://"),
        "tools": sorted(ALLOWED_TOOLS),
    }


def _uid() -> int:
    from app.platform.tenancy import current_user_id

    return current_user_id() or 0


@router.get("/clients")
async def clients():
    return store.list_connected(_uid())


@router.delete("/clients/{client_id}")
async def revoke(client_id: str):
    if not store.revoke_client(client_id, _uid()):
        raise HTTPException(404, "İstemci bulunamadı.")
    return {"ok": True}
