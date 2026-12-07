"""Indeed (tr.indeed.com). Anonim erişim bot korumasıyla engelleniyor; yalnızca
girişli profille çalışır. Ayrıştırıcı bilinen işaretlere (job_seen_beacon,
data-jk, data-testid) dayanır; gerçek HTML ile doğrulanamadığı için fixture
sentetiktir (tests/fixtures/jobs/indeed_*.html)."""

from __future__ import annotations

import re

from app.jobs.collectors.common import (
    SiteSpec, apply_ld, clean, domain_of, ldjson_jobposting, q, run_browser_source,
)
from app.jobs.htmlq import parse_html, to_html
from app.jobs.models import ApplyType, JobPosting

EASY_RE = re.compile(r"kolayca başvur|easily apply|indeed ile başvur", re.I)


def _base(src: dict | None) -> str:
    return ((src or {}).get("base_url") or "https://tr.indeed.com").rstrip("/")


def parse_listing(html: str, src: dict | None = None) -> list[JobPosting]:
    root = parse_html(html)
    base = _base(src)
    out, seen = [], set()
    for a in root.find_all("a", **{"data_jk": re.compile(r".+")}):
        jk = a.get("data-jk")
        if jk in seen:
            continue
        card = a
        while card.parent is not None and not ({"job_seen_beacon", "result"} & card.classes) \
                and card.tag != "li":
            card = card.parent
        title_n = a.find("span") or a
        title = clean(title_n.text())
        if not title:
            continue
        seen.add(jk)
        comp = card.find(None, **{"data_testid": "company-name"})
        loc = card.find(None, **{"data_testid": "text-location"})
        sal = card.find(None, cls="salary-snippet-container") or card.find(None, **{"data_testid": "attribute_snippet_testid"})
        out.append(JobPosting(
            source="indeed", external_id=jk, url=f"{base}/viewjob?jk={jk}", title=title,
            company=clean(comp.text()) if comp else "", location=clean(loc.text()) if loc else "",
            salary=clean(sal.text()) if sal and re.search(r"\d", sal.text()) else "",
            apply_type=ApplyType.EASY_APPLY if EASY_RE.search(card.text()) else ApplyType.UNKNOWN,
        ))
    return out


def parse_detail(html: str, job: JobPosting) -> JobPosting:
    root = parse_html(html)
    job = apply_ld(job, ldjson_jobposting(root))
    desc = root.find("div", id="jobDescriptionText")
    upd: dict = {}
    if desc:
        from app.jobs.sources import html_to_text
        text = html_to_text(to_html(desc))
        if len(text) > len(job.description):
            upd["description"] = text
    if root.find(None, id="indeedApplyButton") or EASY_RE.search(
            " ".join(b.text() for b in root.find_all("button"))):
        upd["apply_type"], upd["apply_url"] = ApplyType.EASY_APPLY, job.url
    else:
        ext = root.find("a", **{"data_testid": "external-apply-button"}) or \
            root.find("a", cls="jobsearch-IndeedApplyButton-newDesign")
        href = ext.get("href") if ext else ""
        if href:
            upd["apply_type"] = ApplyType.EXTERNAL
            upd["apply_url"] = href if href.startswith("http") else "https://" + domain_of(job.url) + href
    return job.model_copy(update=upd)


def build_url(src: dict, query: str, location: str, page: int) -> str:
    url = f"{_base(src)}/jobs?q={q(query)}&sort=date"
    if location:
        url += f"&l={q(location)}"
    if page:
        url += f"&start={10 * page}"
    return url


SPEC = SiteSpec("indeed", parse_listing, parse_detail, build_url, require_login=True)


async def collect(src: dict, cfg: dict) -> list[JobPosting]:
    return await run_browser_source(src, cfg, SPEC)
