"""Gmail alarm maillerinden ilan toplama: bağlantıları çıkarır, ilan sayfalarını getirir."""

from __future__ import annotations

import asyncio

from app.alerts.parser import AlertLink, is_cta
from app.alerts.reader import gmail_credentials, read_alert_links
from app.jobs.models import ApplyType, JobPosting
from app.utils.logger import get_logger

logger = get_logger(__name__)


MISSING_TITLE = "(başlık alınamadı)"


def has_real_title(title: str) -> bool:
    """Başlık boş, yer tutucu ya da CTA metni ("İlanı görüntüle") değilse True."""
    return bool(title) and title != MISSING_TITLE and not is_cta(title)


def skeleton(link: AlertLink) -> JobPosting:
    title = link.title if has_real_title(link.title) else MISSING_TITLE
    return JobPosting(source=link.site, external_id=link.external_id, url=link.url,
                      title=title, company=link.company, location=link.location,
                      apply_type=ApplyType.UNKNOWN, tags=["gmail-alarm"])


def _specs() -> dict:
    from app.jobs.collectors import indeed, kariyernet, linkedin, youthall
    return {"linkedin": linkedin.SPEC, "indeed": indeed.SPEC, "kariyernet": kariyernet.SPEC,
            "youthall": youthall.SPEC}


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
    from app.alerts.enrich import enrich_kariyernet

    async def fill(getter):
        for i, job in enumerate(jobs[:max_details]):
            try:
                jobs[i] = specs[job.source].parse_detail(await getter(job.url), job)
            except Exception as exc:
                logger.warning(f"alarm ilanı alınamadı ({job.url}): {exc}")
            if page_getter is None and jobs[i].source == "kariyernet" and not jobs[i].description:
                jobs[i] = await asyncio.to_thread(enrich_kariyernet, jobs[i])
            await human_pause(3.0, 7.0) if page_getter is None else None

    if page_getter is not None:
        await fill(page_getter)
    else:
        async with browser_session() as context:
            page = await context.new_page()
            await fill(lambda url: _goto(page, url))
    kept = [j for j in jobs if has_real_title(j.title)]
    if len(kept) < len(jobs):  # başlığı bulunamayan ilan kaydedilmez (sonraki alarmda yeniden gelir)
        logger.info(f"alarm: başlığı bulunamayan {len(jobs) - len(kept)} ilan atlandı")
    return kept


async def collect_gmail_alerts(src: dict, cfg: dict) -> list[JobPosting]:
    address, password = gmail_credentials()
    unparsed: list = []
    links = await asyncio.to_thread(read_alert_links, address, password,
                                    int(src.get("days", 7)), int(src.get("max_messages", 60)),
                                    unparsed=unparsed)
    jobs = await fetch_alert_jobs(links, int(src.get("max_details", 20)))
    return jobs + await ai_jobs(unparsed, {j.url for j in jobs})


async def ai_jobs(messages: list, known_urls: set[str], limit: int = 10) -> list[JobPosting]:
    """Ayrıştırıcının tanımadığı alarm iletilerinden yapay zekayla ilan çıkarır (sağlayıcı
    yoksa sessizce boş döner)."""
    from app.alerts.ai_extract import extract_jobs

    out: list[JobPosting] = []
    for msg in messages[:limit]:
        for job in await extract_jobs(msg):
            if job.url not in known_urls:
                known_urls.add(job.url)
                out.append(job)
    return out
