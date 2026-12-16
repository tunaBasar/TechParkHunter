"""ATS biçimini (base/potential/missing/packet) kayıtlı ilanlara geri dönük uygular. Yapay zeka yok.

Sunucu açılışında her kullanıcı için çalışır; yalnız eski biçimdeki (`ats.v` != ATS_VERSION)
ilanları ya da puanı olmayan hazır paketleri işler, yani idempotenttir. Betik:
`uv run python -m scripts.rescore_ats [--apply] [--user N] [--force]`.
"""

from __future__ import annotations

import logging
from pathlib import Path

logger = logging.getLogger(__name__)

from app.jobs.service import ATS_VERSION  # noqa: E402


async def rescore_store(store, ctx, packets: list[dict], *, force: bool = False,
                        apply: bool = True) -> dict:
    from app.apply.generate import cv_text
    from app.jobs.service import ats_score_of, score_packet_text, score_posting

    by_job = {}
    for p in packets:  # en yeni hazır paket (list_packets yeniden eskiye sıralı)
        if p.get("status") == "ready" and p.get("cv") and p["job_id"] not in by_job:
            by_job[p["job_id"]] = p
    jobs, _ = await store.list(limit=1_000_000, include_hidden=True)
    report = {"jobs": len(jobs), "rescored": 0, "packets_scored": 0,
              "base_before": [], "base_after": [], "potential_after": [], "packet_after": []}
    for job in jobs:
        old = job.ats or {}
        packet = by_job.get(job.id)
        need_packet = packet is not None and (force or not (old.get("packet") or {}).get("score") is not None)
        if not force and old.get("v") == ATS_VERSION and not need_packet:
            continue
        scored = score_posting(ctx, job.model_copy(update={"ats": {k: v for k, v in old.items()
                                                                    if k != "packet"}}))
        ats = dict(scored.ats)
        ats["v"] = ATS_VERSION
        if packet is not None:
            prev = old.get("packet") or {}
            ats["packet"] = score_packet_text(ctx, job, cv_text(packet["cv"]),
                                              prev.get("ai_calls"), ats=ats)
            report["packets_scored"] += 1
            report["packet_after"].append(ats["packet"]["score"])
        elif old.get("packet"):
            ats["packet"] = old["packet"]
        if old.get("base", {}).get("score") is not None:
            report["base_before"].append(old["base"]["score"])
        report["base_after"].append(ats["base"]["score"])
        report["potential_after"].append(ats["potential"]["score"])
        report["rescored"] += 1
        if apply:
            await store.update(job.id, {"ats": ats, "ats_score": ats_score_of(ats)})

    def avg(xs):
        return round(sum(xs) / len(xs), 1) if xs else None

    for key in ("base_before", "base_after", "potential_after", "packet_after"):
        xs = report.pop(key)
        report[key + "_avg"] = avg(xs)
    return report


async def rescore_current_user(force: bool = False, apply: bool = True) -> dict:
    """Bağlamdaki kullanıcı. Envanter yoksa ilanlar puansız kalır (no-op)."""
    from app.apply import packets as pk
    from app.config import settings
    from app.jobs.models import JobStore
    from app.jobs.service import cv_context
    from app.platform.db import default_db_path

    try:
        if not Path(settings.CV_INVENTORY_PATH).exists():
            return {"skipped": "envanter yok"}
        ctx = cv_context(settings.CV_INVENTORY_PATH)
        store = JobStore(default_db_path())
        await store.init()
        pk.init()
        return await rescore_store(store, ctx, pk.list_packets(limit=100_000), force=force, apply=apply)
    except Exception:  # noqa: BLE001  açılışı durdurmaz
        logger.exception("ATS geri dönük yeniden hesap yapılamadı")
        return {}
