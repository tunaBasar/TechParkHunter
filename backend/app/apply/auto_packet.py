"""Otomatik paket: değerlendirmeden sonra uygun ilanlar için paketi kendiliğinden başlatır.

Aday: yapay zeka kararı `apply`; ya da karar `skip` değilken ATS puanı `outreach_threshold`
üstünde. Paketi olan, başvurulmuş, aynı firmaya başvurulmuş ya da kapatılmış ilanlar atlanır.
Günlük sınır `auto_packet_daily_limit` (varsayılan 5, 0 kapalı, kod üst sınırı 20).
Sağlayıcı (cv görevi) atanmamışsa ya da kullanım sınırındaysa hiçbir şey yapmaz.
"""

from __future__ import annotations

import logging

from app.ai.providers.base import ProviderLimited
from app.platform import activity
from app.platform.settings import get_setting

log = logging.getLogger(__name__)

MAX_DAILY = 20
DEFAULT_DAILY = 5
CLOSED = {"applied", "skipped", "interview", "rejected"}


def clamp_limit(v) -> int:
    try:
        n = int(v)
    except (TypeError, ValueError):
        return DEFAULT_DAILY
    return max(0, min(MAX_DAILY, n))


def daily_limit() -> int:
    return clamp_limit(get_setting("auto_packet_daily_limit", DEFAULT_DAILY))


def _provider_ready() -> bool:
    from app.ai.providers.registry import get_registry

    try:
        return bool(get_registry().routing().get("cv"))
    except Exception:  # noqa: BLE001
        return False


async def run_auto_packets(store) -> dict:
    from app.apply import packets

    limit = daily_limit()
    if limit <= 0:
        return {"started": 0, "skipped": "kapalı"}
    if not _provider_ready():
        return {"started": 0, "skipped": "sağlayıcı yok"}
    from app.ai.providers.registry import get_registry

    limited = get_registry().limit_for_task("cv")
    if limited:
        log.info("Otomatik paket atlandı: %s", limited)
        return {"started": 0, "skipped": "sağlayıcı kullanım sınırında"}
    remaining = limit - activity.count_today("auto_packet")
    if remaining <= 0:
        return {"started": 0, "skipped": "günlük sınır doldu"}
    try:
        threshold = int(get_setting("outreach_threshold", 70))
    except (TypeError, ValueError):
        threshold = 70
    jobs, _ = await store.list(limit=1000)
    cands = []
    for j in jobs:
        decision = (j.ai_eval or {}).get("decision")
        if getattr(j.status, "value", j.status) in CLOSED or decision == "skip":
            continue
        if decision == "apply":
            cands.append((0, -(j.ats_score or 0), j))
        elif (j.ats_score or 0) >= threshold:
            cands.append((1, -(j.ats_score or 0), j))
    cands.sort(key=lambda t: t[:2])
    packets.init()
    started, seen_companies = [], set()
    for _, _, j in cands:
        if len(started) >= remaining:
            break
        key = packets.normalize_company(j.company)
        if packets.get_packet_for_job(j.id) or packets.already_applied_job(j.id, j):
            continue
        if key and (key in seen_companies or packets.company_history(j.company, exclude_ref=packets.job_ref(j.id))):
            continue
        try:
            await packets.start_packet(j.id)
        except ProviderLimited as exc:
            log.info("Otomatik paket durdu: %s", exc)
            break
        except Exception:  # noqa: BLE001 - tek ilanın hatası diğerlerini durdurmaz
            log.exception("Otomatik paket başlatılamadı: %s", j.id)
            continue
        if key:
            seen_companies.add(key)
        activity.record("auto_packet", f"{j.company} {j.title}".strip(), j.id)
        started.append(j.id)
    return {"started": len(started), "job_ids": started}
