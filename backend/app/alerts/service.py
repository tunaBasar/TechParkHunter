"""Gmail alarm maillerinden ilan toplama: bağlantıları çıkarır, ilan sayfalarını getirir."""

from __future__ import annotations

import asyncio

from app.alerts.parser import AlertLink
from app.alerts.reader import gmail_credentials, read_alert_links
from app.jobs.models import ApplyType, JobPosting
from app.utils.logger import get_logger

logger = get_logger(__name__)


def skeleton(link: AlertLink) -> JobPosting:
    return JobPosting(source=link.site, external_id=link.external_id, url=link.url,
                      title=link.title or "(başlık alınamadı)", apply_type=ApplyType.UNKNOWN,
                      tags=["gmail-alarm"])


def _specs() -> dict:
    from app.jobs.collectors import indeed, kariyernet, linkedin
    return {"linkedin": linkedin.SPEC, "indeed": indeed.SPEC, "kariyernet": kariyernet.SPEC}


async def fetch_alert_jobs(links: list[AlertLink], max_details: int = 20,
                           page_getter=None) -> list[JobPosting]:
    """Her bağlantı için ilan sayfasını açar (yavaş, sınırlı). `page_getter(url) -> html`
    testte sahte verilebilir; yoksa kalıcı tarayıcı profili kullanılır."""
    from app.automation.browser import browser_session, human_pause
    from app.jobs.collectors.common import _goto

    specs = _specs()
    jobs = [skeleton(l) for l in links]
    if not jobs:
        return jobs

    async def fill(getter):
        for i, job in enumerate(jobs[:max_details]):
            try:
                jobs[i] = specs[job.source].parse_detail(await getter(job.url), job)
            except Exception as exc:
                logger.warning(f"alarm ilanı alınamadı ({job.url}): {exc}")
            await human_pause(3.0, 7.0) if page_getter is None else None

    if page_getter is not None:
        await fill(page_getter)
    else:
        async with browser_session() as context:
            page = await context.new_page()
            await fill(lambda url: _goto(page, url))
    return jobs


async def collect_gmail_alerts(src: dict, cfg: dict) -> list[JobPosting]:
    address, password = gmail_credentials()
    links = await asyncio.to_thread(read_alert_links, address, password,
                                    int(src.get("days", 7)), int(src.get("max_messages", 60)))
    return await fetch_alert_jobs(links, int(src.get("max_details", 20)))
