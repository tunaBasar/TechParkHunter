"""Claude Desktop bağlantı uçları (main.py'de prefix /api/claude-desktop).

GET  /status   claude_desktop_config.json'da `techparkhunter` girdisi var mı
POST /connect  girdiyi ekler/günceller (önce yedek); geçersiz JSON'da 409, dosyaya dokunulmaz
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from app.mcp import claude_config
from app.mcp.tools import ALLOWED_TOOLS

router = APIRouter()


def _data_dir() -> str:
    from app.platform.tenancy import root_data_dir

    return str(root_data_dir())


@router.get("/status")
async def status():
    return {**claude_config.status(), "server_name": claude_config.SERVER_NAME,
            "tools": sorted(ALLOWED_TOOLS)}


@router.post("/connect")
async def connect(request: Request):
    app_url = str(request.base_url).rstrip("/")
    try:
        return claude_config.connect(_data_dir(), app_url)
    except claude_config.ConfigError as exc:
        raise HTTPException(409, str(exc)) from exc
