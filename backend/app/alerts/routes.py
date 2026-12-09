from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from typing import Optional

from app.alerts.setup import approve_alert, propose_from_sources, reject_alert
from app.alerts.store import AlertStore
from app.api.deps import get_settings
from app.config import Settings

router = APIRouter()


def get_alert_store() -> AlertStore:
    return AlertStore(get_settings().DATABASE_URL)


async def init() -> None:
    await get_alert_store().init()


class NotificationItem(BaseModel):
    package: str = Field(min_length=3, max_length=200)
    app: str = Field(default="", max_length=100)
    title: str = Field(default="", max_length=300)
    text: str = Field(default="", max_length=4000)
    posted_at: Optional[str] = Field(default=None, max_length=64)

    @field_validator("package")
    @classmethod
    def _pkg(cls, v: str) -> str:
        from app.alerts.notifications import PACKAGE_RE

        if not PACKAGE_RE.match(v):
            raise ValueError("Geçersiz paket adı")
        return v


class NotificationBody(BaseModel):
    items: list[NotificationItem] = Field(max_length=50)


@router.post("/notifications")
async def post_notifications(body: NotificationBody):
    """Telefonun yakaladığı iş uygulaması bildirimleri. İçerik loglanmaz."""
    from app.alerts import notifications as nt

    items = [i.model_dump() for i in body.items if i.title.strip() or i.text.strip()]
    for i in items:
        i["title"], i["text"] = i["title"].strip(), i["text"].strip()
    out = nt.add_items(items)
    out["received"] = len(body.items)
    out["duplicates"] = len(body.items) - out["created"]
    return out


@router.get("/notifications")
async def get_notifications(limit: int = Query(20, ge=1, le=100)):
    from app.alerts import notifications as nt

    return {"items": nt.list_recent(limit)}


@router.get("")
async def list_alerts(status: Optional[str] = None, store: AlertStore = Depends(get_alert_store)):
    return {"alerts": await store.list(status)}


@router.post("/propose")
async def propose(store: AlertStore = Depends(get_alert_store),
                  settings: Settings = Depends(get_settings)):
    created = await propose_from_sources(store, settings.DATA_DIR)
    return {"created": len(created)}


@router.post("/{alert_id}/approve")
async def approve(alert_id: int, store: AlertStore = Depends(get_alert_store)):
    try:
        return await approve_alert(store, alert_id)
    except KeyError:
        raise HTTPException(404, "Alarm bulunamadı")
    except ValueError as exc:
        raise HTTPException(409, str(exc))


@router.post("/{alert_id}/reject")
async def reject(alert_id: int, store: AlertStore = Depends(get_alert_store)):
    try:
        return await reject_alert(store, alert_id)
    except KeyError:
        raise HTTPException(404, "Alarm bulunamadı")
    except ValueError as exc:
        raise HTTPException(409, str(exc))
