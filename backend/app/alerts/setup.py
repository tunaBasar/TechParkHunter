"""Onaylanan alarmı sitede kuran kod (canlı test edilemez; sahte sayfayla birim testli).

Tasarım: her site için bir `Recipe`: arama sayfasının adresi, alarm düğmesi
adayları (sırayla denenir), isteğe bağlı onay düğmesi ve başarı göstergesi.
Akış asla bir başvuru/gönder düğmesine basmaz; yalnızca "alarm oluştur"
anahtarına. Giriş yoksa `NeedsLogin`. Kurulum bayrakla korunur.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Awaitable, Callable

from app.alerts.store import AlertStore
from app.automation.browser import human_pause, is_login_wall
from app.config import settings
from app.jobs.collectors import NeedsLogin
from app.jobs.collectors import indeed, kariyernet, linkedin


class AlertSetupDisabled(RuntimeError):
    pass


class AlertSetupFailed(RuntimeError):
    pass


FORBIDDEN_LABELS = ("başvur", "apply", "gönder", "submit", "send", "connect", "bağlantı")


@dataclass(frozen=True)
class Recipe:
    build_url: Callable[[dict, str, str, int], str]
    toggle_selectors: tuple[str, ...]
    confirm_selectors: tuple[str, ...] = ()
    success_selectors: tuple[str, ...] = ()
    success_texts: tuple[str, ...] = ()


RECIPES: dict[str, Recipe] = {
    "linkedin": Recipe(
        linkedin.build_url,
        toggle_selectors=("button.jobs-search-create-alert__toggle", "input[role='switch'][id*='alert']",
                          "button[aria-label*='alert' i]", "button[aria-label*='uyarı' i]"),
        success_selectors=("button.jobs-search-create-alert__toggle[aria-checked='true']",
                           "input[role='switch'][aria-checked='true']"),
        success_texts=("alert created", "uyarı oluşturuldu", "uyarısı oluşturuldu"),
    ),
    "indeed": Recipe(
        indeed.build_url,
        toggle_selectors=("button[data-testid*='alert' i]", "button:has-text('E-posta ile bildir')",
                          "button:has-text('Yeni ilanlar için e-posta')"),
        confirm_selectors=("button:has-text('Alarm oluştur')", "button:has-text('Kaydet')"),
        success_texts=("alarm oluşturuldu", "e-posta uyarısı", "alert created"),
    ),
    "kariyernet": Recipe(
        kariyernet.build_url,
        toggle_selectors=("button:has-text('Alarm Kur')", "button:has-text('İş Alarmı Oluştur')",
                          "[data-test*='alarm' i]"),
        confirm_selectors=("button:has-text('Kaydet')",),
        success_texts=("alarm oluşturuldu", "alarmınız kaydedildi"),
    ),
}


def _safe_label(label: str) -> bool:
    low = (label or "").lower()
    return not any(w in low for w in FORBIDDEN_LABELS)


async def _click_first(page, selectors: tuple[str, ...]) -> bool:
    for sel in selectors:
        loc = page.locator(sel).first
        try:
            if await loc.count() == 0 or not await loc.is_visible():
                continue
            label = (await loc.inner_text()) if await loc.evaluate("e => e.tagName !== 'INPUT'") else ""
            label = f"{label} {await loc.get_attribute('aria-label') or ''}"
        except Exception:
            continue
        if not _safe_label(label):
            continue  # başvuru/gönder benzeri etiketli düğmeye asla basılmaz
        await loc.click()
        return True
    return False


async def apply_recipe(page, site: str, alert: dict) -> None:
    """Sayfa üzerinde alarmı kurar. Başarısızlıkta AlertSetupFailed / NeedsLogin."""
    recipe = RECIPES.get(site)
    if recipe is None:
        raise AlertSetupFailed(f"{site} için alarm kurulumu desteklenmiyor.")
    await page.goto(recipe.build_url({}, alert["query"], alert.get("location", ""), 0),
                    wait_until="domcontentloaded", timeout=30000)
    await human_pause(2.0, 4.0)
    if await is_login_wall(page):
        raise NeedsLogin(f"{site} oturumu yok; alarm kurulamadı.")
    if not await _click_first(page, recipe.toggle_selectors):
        raise AlertSetupFailed("Alarm düğmesi bulunamadı (site arayüzü değişmiş olabilir).")
    await human_pause(1.5, 3.0)
    if recipe.confirm_selectors:
        await _click_first(page, recipe.confirm_selectors)
        await human_pause(1.5, 3.0)
    for sel in recipe.success_selectors:
        if await page.locator(sel).count():
            return
    body = (await page.inner_text("body")).lower()
    if any(t in body for t in recipe.success_texts):
        return
    raise AlertSetupFailed("Alarmın kurulduğu doğrulanamadı.")


async def setup_alert_on_site(alert: dict, session_factory=None) -> None:
    """Bayrak kapalıysa AlertSetupDisabled. `session_factory` testte sahte bağlam verir."""
    if not settings.ALERTS_LIVE_SETUP:
        raise AlertSetupDisabled("Canlı alarm kurulumu kapalı (ALERTS_LIVE_SETUP=false).")
    if session_factory is None:
        from app.automation.browser import browser_session as session_factory
    async with session_factory() as context:
        page = await context.new_page()
        await apply_recipe(page, alert["site"], alert)


async def approve_alert(store: AlertStore, alert_id: int, session_factory=None) -> dict:
    """proposed -> approved; bayrak açıksa sitede kurar ve active yapar."""
    alert = await store.get(alert_id)
    if alert is None:
        raise KeyError(alert_id)
    if alert["status"] not in ("proposed", "approved"):
        raise ValueError(f"'{alert['status']}' durumundaki alarm onaylanamaz.")
    await store.set_status(alert_id, "approved")
    try:
        await setup_alert_on_site(alert, session_factory)
    except AlertSetupDisabled as exc:
        await store.set_status(alert_id, "approved", str(exc))
    except NeedsLogin as exc:
        await store.set_status(alert_id, "approved", f"needs_login: {exc}")
    except Exception as exc:
        await store.set_status(alert_id, "approved", f"kurulamadı: {exc}"[:300])
    else:
        await store.set_status(alert_id, "active")
    return await store.get(alert_id)


async def reject_alert(store: AlertStore, alert_id: int) -> dict:
    alert = await store.get(alert_id)
    if alert is None:
        raise KeyError(alert_id)
    if alert["status"] == "active":
        raise ValueError("Kurulu alarm buradan reddedilemez.")
    await store.set_status(alert_id, "rejected")
    return await store.get(alert_id)


async def propose_from_sources(store: AlertStore, data_dir: str) -> list[int]:
    """Açık kaynakların sorgu x konum çiftlerinden alarm önerileri üretir."""
    from app.jobs.collectors.common import queries_and_locations
    from app.jobs.sources import load_sources

    created = []
    for src in load_sources(data_dir)["sources"]:
        if src["type"] not in RECIPES or not src.get("enabled"):
            continue
        for query, location in queries_and_locations(src):
            new = await store.propose(src["type"], query, location, "Kaynak ayarlarından öneri")
            if new:
                created.append(new)
    return created
