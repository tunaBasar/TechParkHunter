from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse, Response

from app.jobs import logo

router = APIRouter()

_HIT = "public, max-age=2592000, immutable"
_MISS = "public, max-age=86400"


@router.get("")
async def get_logo(domain: str = Query("", max_length=253)):
    res = await logo.get_logo(domain)
    if res[0] == "invalid":
        return JSONResponse({"detail": "Geçersiz alan adı"}, status_code=400)
    if res[0] == "miss":
        return JSONResponse({"detail": "Logo bulunamadı"}, status_code=404,
                            headers={"Cache-Control": _MISS})
    return Response(res[1], media_type=res[2],
                    headers={"Cache-Control": _HIT, "X-Content-Type-Options": "nosniff",
                             "Content-Security-Policy": "default-src 'none'; sandbox"})
