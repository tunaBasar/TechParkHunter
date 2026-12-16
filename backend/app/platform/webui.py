"""Derlenmiş web arayüzünü (web/dist, `npx expo export -p web`) aynı süreçten sunar.

/api, /health ve /docs uçları API'ye aittir; bilinmeyen /api yolu JSON 404 döner.
Diğer GET yolları: dosya varsa dosya, yoksa index.html (SPA geri düşüşü, Expo Router
istemci tarafında yönlendirir). web/dist yoksa kök anlaşılır bir JSON gösterir.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse

API_PREFIXES = ("api/", "api", "indir/", "health", "docs", "redoc", "openapi.json")


def dist_dir() -> Path:
    from app.config import settings

    return Path(settings.WEB_DIST)


def _safe_file(root: Path, rel: str) -> Path | None:
    if not rel:
        return None
    try:
        p = (root / rel).resolve()
        p.relative_to(root.resolve())
    except (ValueError, OSError):
        return None
    return p if p.is_file() else None


def repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


def latest_extension_zip() -> Path | None:
    """extension/.output altındaki en yeni *-chrome.zip (install.sh `npm run zip` ile üretir)."""
    out = repo_root() / "extension" / ".output"
    zips = sorted(out.glob("*-chrome.zip"), key=lambda p: p.stat().st_mtime) if out.is_dir() else []
    return zips[-1] if zips else None


def install(app: FastAPI) -> None:
    @app.get("/indir/eklenti.html", include_in_schema=False)
    async def _ext_page():
        page = repo_root() / "scripts" / "local" / "eklenti.html"
        if not page.is_file():
            raise HTTPException(404, "Kurulum sayfası bulunamadı.")
        return FileResponse(page, media_type="text/html; charset=utf-8", headers={"Cache-Control": "no-cache"})

    @app.get("/indir/eklenti.zip", include_in_schema=False)
    async def _ext_zip():
        z = latest_extension_zip()
        if z is None:
            raise HTTPException(404, "Eklenti derlenmemiş: cd extension && npm ci && npm run zip")
        return FileResponse(z, media_type="application/zip", filename=z.name,
                            headers={"Cache-Control": "no-cache"})

    @app.get("/", include_in_schema=False)
    async def _root():
        index = dist_dir() / "index.html"
        if index.is_file():
            return FileResponse(index, headers={"Cache-Control": "no-cache"})
        return {"status": "running", "app": "TechPark Hunter",
                "web": "Arayüz derlenmemiş: cd web && npx expo export -p web"}

    @app.get("/{path:path}", include_in_schema=False)
    async def _spa(path: str):
        if path == "api" or path.startswith(API_PREFIXES):
            raise HTTPException(404, "Bulunamadı.")
        root = dist_dir()
        f = _safe_file(root, path)
        if f is not None:
            cache = "public, max-age=31536000, immutable" if "/_expo/" in f"/{path}" else "no-cache"
            return FileResponse(f, headers={"Cache-Control": cache})
        index = root / "index.html"
        if index.is_file():
            return FileResponse(index, headers={"Cache-Control": "no-cache"})
        return JSONResponse({"detail": "Arayüz derlenmemiş."}, status_code=404)
