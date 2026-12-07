"""LinkedIn: arama sonuçları, ilan detayı, Easy Apply / dış başvuru ayrımı.

Hem herkese açık (misafir) hem girişli sayfa düzenini tanır. Girişli düzen
sınıfları gerçek oturumla doğrulanamadı; ayrıştırıcı birkaç bilinen
alternatifi dener ve bulamazsa boş döner (toplayıcı hata vermez).
"""

from __future__ import annotations

import re

from app.jobs.collectors.common import (
    SiteSpec, apply_ld, clean, ldjson_jobposting, q, run_browser_source,
)
from app.jobs.htmlq import Node, parse_html
from app.jobs.models import ApplyType, JobPosting

EASY_RE = re.compile(r"easy apply|kolay başvuru|kolay basvuru", re.I)


def _job_id(card: Node) -> str:
    for n in (card, *card.iter()):
        urn = n.attrs.get("data-entity-urn", "")
        m = re.search(r"jobPosting:(\d+)", urn)
        if m:
            return m.group(1)
        for k in ("data-job-id", "data-occludable-job-id"):
            if n.attrs.get(k, "").isdigit():
                return n.attrs[k]
    return ""


def _id_from_url(url: str) -> str:
    m = re.search(r"/jobs/view/(?:[^/?]*-)?(\d{6,})", url or "")
    return m.group(1) if m else ""


def parse_listing(html: str, src: dict | None = None) -> list[JobPosting]:
    root = parse_html(html)
    cards = root.find_all("div", cls="base-search-card") or root.find_all("div", cls="job-card-container")
    if not cards:
        cards = [n for n in root.find_all("li") if n.attrs.get("data-occludable-job-id")]
    out, seen = [], set()
    for c in cards:
        link = c.find("a", cls="base-card__full-link") or c.find("a", cls="job-card-list__title") \
            or c.find("a", href=re.compile(r"/jobs/view/"))
        jid = _job_id(c) or _id_from_url(link.get("href") if link else "")
        if not jid or jid in seen:
            continue
        seen.add(jid)
        title_n = c.find(None, cls="base-search-card__title") or c.find(None, cls="job-card-list__title")
        title = clean(title_n.text() if title_n else (link.text() if link else ""))
        if not title:
            continue
        comp = c.find(None, cls="base-search-card__subtitle") \
            or c.find(None, cls="artdeco-entity-lockup__subtitle")
        loc = c.find(None, cls="job-search-card__location") \
            or c.find(None, cls="job-card-container__metadata-item")
        when = c.find("time")
        text = c.text()
        out.append(JobPosting(
            source="linkedin", external_id=jid, url=f"https://www.linkedin.com/jobs/view/{jid}/",
            title=title, company=clean(comp.text()) if comp else "",
            location=clean(loc.text()) if loc else "",
            posted_at=(when.get("datetime") or None) if when else None,
            apply_type=ApplyType.EASY_APPLY if EASY_RE.search(text) else ApplyType.UNKNOWN,
        ))
    return out


def parse_detail(html: str, job: JobPosting) -> JobPosting:
    root = parse_html(html)
    job = apply_ld(job, ldjson_jobposting(root))
    desc_n = root.find(None, cls="show-more-less-html__markup") or root.find(None, cls="jobs-description__content")
    if desc_n and len(desc_n.text()) > len(job.description):
        from app.jobs.sources import html_to_text
        from app.jobs.htmlq import to_html
        job = job.model_copy(update={"description": html_to_text(to_html(desc_n))})
    apply_type, apply_url = ApplyType.UNKNOWN, ""
    for n in root.find_all():
        ctrl = n.attrs.get("data-tracking-control-name", "")
        cls = n.attrs.get("class", "")
        if "apply-link-offsite" in ctrl and n.get("href"):
            apply_type, apply_url = ApplyType.EXTERNAL, n.get("href")
            break
        if "jobs-apply-button" in cls:
            label = n.text() + " " + n.get("aria-label")
            if EASY_RE.search(label):
                apply_type = ApplyType.EASY_APPLY
            else:
                apply_type = ApplyType.EXTERNAL
                apply_url = n.get("href") or job.url
            break
    # Misafir görünümünde "onsite" düğmesi giriş gerektirir; türü bilinmez bırakılır.
    upd = {}
    if apply_type != ApplyType.UNKNOWN:
        upd["apply_type"] = apply_type
        upd["apply_url"] = apply_url or (job.url if apply_type == ApplyType.EASY_APPLY else "")
    crit = [clean(x.text()) for x in root.find_all(None, cls="description__job-criteria-item")]
    if crit:
        upd["tags"] = list(dict.fromkeys(crit))
    return job.model_copy(update=upd)


def build_url(src: dict, query: str, location: str, page: int) -> str:
    url = f"https://www.linkedin.com/jobs/search/?keywords={q(query)}&sortBy=DD&start={25 * page}"
    if location:
        url += f"&location={q(location)}"
    if src.get("remote_only"):
        url += "&f_WT=2"
    return url


SPEC = SiteSpec("linkedin", parse_listing, parse_detail, build_url, require_login=True)


async def collect(src: dict, cfg: dict) -> list[JobPosting]:
    return await run_browser_source(src, cfg, SPEC)
