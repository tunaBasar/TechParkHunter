"""Jobgether: uzaktan ilanlar. Başvuru her zaman şirketin kendi sistemine gider."""

from __future__ import annotations

import re
from urllib.parse import urljoin

from app.jobs.collectors.common import (
    SiteSpec, apply_ld, clean, domain_of, ldjson_jobposting, q, run_browser_source,
)
from app.jobs.htmlq import parse_html
from app.jobs.models import ApplyType, JobPosting

BASE = "https://jobgether.com"


def parse_listing(html: str, src: dict | None = None) -> list[JobPosting]:
    root = parse_html(html)
    out, seen = [], set()
    for a in root.find_all("a", href=re.compile(r"^/offer/")):
        slug = a.get("href").split("/offer/", 1)[1].split("?")[0]
        ext = slug.split("-", 1)[0]
        title = clean(a.text())
        if not title or ext in seen:
            continue
        seen.add(ext)
        # Kartı, yalnızca bu ilanı içeren en büyük atası olarak bul.
        card = a
        while card.parent is not None and len(
                {x.get("href") for x in card.parent.find_all("a", href=re.compile(r"^/offer/"))}) == 1:
            card = card.parent
        comp_a = card.find("a", href=re.compile(r"^/remote-jobs/company-"))
        remote_from = card.find("a", href=re.compile(r"^/remote-jobs/(?!company-)[a-z-]+$"))
        text = card.text()
        sal = re.search(r"[$€£]\s?\d[\d.,]*[KkMm]?(?:\s?[–-]\s?[$€£]?\s?\d[\d.,]*[KkMm]?)?", text)
        out.append(JobPosting(
            source="jobgether", external_id=ext, url=urljoin(BASE, "/offer/" + slug), title=title,
            company=clean(comp_a.text()) if comp_a else "",
            location=clean(remote_from.text()) if remote_from else "Remote", remote=True,
            salary=sal.group(0) if sal else "", apply_type=ApplyType.EXTERNAL,
        ))
    return out


def parse_detail(html: str, job: JobPosting) -> JobPosting:
    root = parse_html(html)
    job = apply_ld(job, ldjson_jobposting(root))
    upd: dict = {"remote": True}
    for a in root.find_all("a", **{"data_role": re.compile(r"^apply")}):
        href = a.get("href")
        if href.startswith("http") and "jobgether.com" not in domain_of(href):
            upd["apply_url"], upd["apply_type"] = href, ApplyType.EXTERNAL
            break
    return job.model_copy(update=upd)


def build_url(src: dict, query: str, location: str, page: int) -> str:
    url = f"{BASE}/search-offers?keyword={q(query)}"
    return url + (f"&page={page + 1}" if page else "")


SPEC = SiteSpec("jobgether", parse_listing, parse_detail, build_url, require_login=False)


async def collect(src: dict, cfg: dict) -> list[JobPosting]:
    return await run_browser_source(src, cfg, SPEC)
