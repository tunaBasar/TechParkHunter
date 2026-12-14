"""Techcareer.net: teknoloji ilanları; staj ve deneyimsiz listeleri (herkese açık, sunucuda işlenmiş)."""

from __future__ import annotations

import json
import re
from urllib.parse import urljoin

from app.jobs.collectors.common import (
    SiteSpec, clean, domain_of, level_paths, run_browser_source,
)
from app.jobs.htmlq import parse_html
from app.jobs.models import ApplyType, JobPosting

BASE = "https://www.techcareer.net"
# Plan seviyesi -> sitenin liste süzgeci (/jobs/<yol>).
LEVEL_PATHS = {"intern": "stajyer", "entry": "deneyimsiz", "junior": "deneyimsiz"}


def _ext(url: str) -> str:
    return url.rstrip("/").rsplit("/", 1)[-1]


def parse_listing(html: str, src: dict | None = None) -> list[JobPosting]:
    root = parse_html(html)
    out, seen = [], set()
    for a in root.find_all("a", data_test="single-job-item"):
        href = a.get("href")
        if "/jobs/detail/" not in href:
            continue
        url = urljoin(BASE, href)
        ext = _ext(url)
        title_n = a.find(None, data_test="single-job-title")
        title = clean(title_n.text() if title_n else "")
        if not title or ext in seen:
            continue
        seen.add(ext)
        comp = a.find(None, data_test="single-job-company-name")
        place = clean((a.find(None, data_test="single-job-location-and-work-place") or a).text()) \
            if a.find(None, data_test="single-job-location-and-work-place") else ""
        # "İstanbul(Avr.) / Türkiye (İş Yerinde)": çalışma şekli parantezde.
        m = re.match(r"^(.*?)\s*\(([^()]*)\)\s*$", place)
        loc, mode = (m.group(1), m.group(2)) if m else (place, "")
        out.append(JobPosting(
            source="techcareer", external_id=ext, url=url, title=title,
            company=clean(comp.text()) if comp else "", location=loc.strip(),
            remote=True if "uzaktan" in mode.lower() else None, tags=[mode] if mode else [],
        ))
    return out


def _next_data(root) -> dict:
    s = root.find("script", id="__NEXT_DATA__")
    if not s:
        return {}
    try:
        return json.loads("".join(c.data for c in s.children))
    except ValueError:
        return {}


def parse_detail(html: str, job: JobPosting) -> JobPosting:
    from app.jobs.sources import html_to_text

    root = parse_html(html)
    detail = ((_next_data(root).get("props") or {}).get("pageProps") or {}).get("jobDetail") or {}
    head, content = detail.get("head") or {}, detail.get("content") or {}
    if not head:
        return job
    upd: dict = {}
    if clean(head.get("title") or ""):
        upd["title"] = clean(head["title"])
    desc = html_to_text(content.get("description") or "")
    if desc:
        upd["description"] = desc
    if head.get("startDate"):
        upd["posted_at"] = str(head["startDate"])
    company = (head.get("company") or {}).get("name")
    if company and not job.company and not head.get("isCompanyHidden"):
        upd["company"] = clean(company)
    if head.get("location") and not job.location:
        upd["location"] = clean(head["location"])
    places = [clean(x) for x in head.get("workPlaces") or []]
    if any("uzaktan" in p.lower() for p in places):
        upd["remote"] = True
    tags = [*job.tags, *places, *(clean(x) for x in head.get("typeOfWorks") or []),
            *(clean(x) for x in head.get("yearsOfExperiences") or [])]
    if head.get("endDate"):
        tags.append(f"son başvuru: {str(head['endDate'])[:10]}")
    upd["tags"] = list(dict.fromkeys(t for t in tags if t))
    # applyLink doluysa başvuru firmanın kendi sayfasında; boşsa Techcareer içinde.
    link = (head.get("applyLink") or "").strip()
    if link.startswith("http") and not domain_of(link).endswith("techcareer.net"):
        upd["apply_type"] = ApplyType.EXTERNAL
        upd["apply_url"] = link
    else:
        upd["apply_type"] = ApplyType.EASY_APPLY
        upd["apply_url"] = job.url
    return job.model_copy(update=upd)


def build_url(src: dict, query: str, location: str, page: int) -> str:
    # `query` burada seviye listesinin yoludur (collect doldurur); anahtar kelime süzgeci
    # başlık süzgecine (title_keywords) bırakılır, site sorgu parametresini sunucuda işlemiyor.
    url = f"{BASE}/jobs/{query}" if query else f"{BASE}/jobs"
    return url + (f"?jobs%5Bpage%5D={page}" if page else "")


SPEC = SiteSpec("techcareer", parse_listing, parse_detail, build_url, require_login=False)


async def collect(src: dict, cfg: dict) -> list[JobPosting]:
    run_src = {**src, "queries": level_paths(src, LEVEL_PATHS), "locations": [""]}
    return await run_browser_source(run_src, cfg, SPEC)
