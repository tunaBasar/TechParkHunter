"""Youthall: staj / yeni mezun / genç profesyonel ilanları (herkese açık liste)."""

from __future__ import annotations

import re
from urllib.parse import urljoin

from app.ats.engine import fold
from app.jobs.collectors.common import (
    SiteSpec, apply_ld, clean, ldjson_jobposting, q, run_browser_source,
)
from app.jobs.htmlq import parse_html
from app.jobs.models import ApplyType, JobPosting

BASE = "https://www.youthall.com"


def parse_listing(html: str, src: dict | None = None) -> list[JobPosting]:
    root = parse_html(html)
    out, seen = [], set()
    for row in root.find_all("div", cls="jobs-row"):
        a = row.find("a", cls="jobs-row__link")
        if not a or not a.get("href"):
            continue
        url = urljoin(BASE, a.get("href"))
        ext = "/".join(url.rstrip("/").split("/")[4:])  # dil önekini at: company/slug_id
        title_n = row.find("h5")
        title = clean(title_n.text() if title_n else "")
        if not title or ext in seen:
            continue
        seen.add(ext)
        comp = row.find(None, cls="jobs-row__company")
        tags = [clean(t.text()) for t in row.find_all(None, cls="jobs-tag")]
        # Etiketler sırayla: çalışma türü, son başvuru tarihi, konum.
        loc = tags[2].rstrip(" +") if len(tags) >= 3 else ""
        out.append(JobPosting(
            source="youthall", external_id=ext, url=url, title=title,
            company=clean(comp.text()) if comp else "", location=loc,
            tags=[t for t in tags[:1] if t],
            description=clean((row.find(None, cls="jobs-row__desc") or row).text())
            if row.find(None, cls="jobs-row__desc") else "",
        ))
    return out


def parse_detail(html: str, job: JobPosting) -> JobPosting:
    root = parse_html(html)
    ld = ldjson_jobposting(root)
    job = apply_ld(job, ld)
    upd: dict = {}
    # Youthall'da başvuru site içindedir; JSON-LD directApply bunu belirtir.
    apply_a = root.find("a", href=re.compile(r"/apply/?$"))
    if ld.get("directApply") or apply_a:
        upd["apply_type"] = ApplyType.EASY_APPLY
        upd["apply_url"] = urljoin(BASE, apply_a.get("href")) if apply_a else job.url
    if ld.get("validThrough"):
        upd["tags"] = list(dict.fromkeys([*job.tags, f"son başvuru: {str(ld['validThrough'])[:10]}"]))
    return job.model_copy(update=upd)


def build_url(src: dict, query: str, location: str, page: int) -> str:
    slug = fold(location).replace(" ", "-") if location else ""
    path = f"/tr/is-ilanlari/{slug}/" if slug else "/tr/is-ilanlari/"
    params = []
    if query:
        params.append(f"q={q(query)}")
    if page:
        params.append(f"page={page + 1}")
    return BASE + path + ("?" + "&".join(params) if params else "")


SPEC = SiteSpec("youthall", parse_listing, parse_detail, build_url, require_login=False)


async def collect(src: dict, cfg: dict) -> list[JobPosting]:
    return await run_browser_source(src, cfg, SPEC)
