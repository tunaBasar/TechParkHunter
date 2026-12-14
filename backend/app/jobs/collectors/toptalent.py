"""Toptalent.co: staj ve yeni mezun ilan listeleri (herkese açık; liste kaydırınca JS ile uzar)."""

from __future__ import annotations

from urllib.parse import urljoin

from app.jobs.collectors.common import (
    SiteSpec, apply_ld, clean, ldjson_jobposting, level_paths, run_browser_source,
)
from app.jobs.htmlq import parse_html
from app.jobs.models import ApplyType, JobPosting

BASE = "https://toptalent.co"
# Plan seviyesi -> sitenin liste sayfası (/is-ilanlari/<yol>).
LEVEL_PATHS = {"intern": "staj-ilanlari", "entry": "yeni-mezun-is-ilanlari",
               "junior": "yeni-mezun-is-ilanlari"}
EMPLOYMENT = {"INTERN": "Staj", "FULL_TIME": "Tam zamanlı", "PART_TIME": "Yarı zamanlı"}


def parse_listing(html: str, src: dict | None = None) -> list[JobPosting]:
    root = parse_html(html)
    out, seen = [], set()
    for a in root.find_all("a", cls="position"):
        href = a.get("href")
        if not href or href.startswith(("#", "javascript")):
            continue
        url = urljoin(BASE + "/", href)
        ext = url.rstrip("/").rsplit("/", 1)[-1]
        title_n = a.find("h5", cls="card-title")
        title = clean(title_n.text() if title_n else "")
        if not title or ext in seen:
            continue
        seen.add(ext)
        company, loc = "", ""
        p = a.find("p", cls="card-text")
        if p:
            loc_n = p.find("span")
            loc = clean(loc_n.text()) if loc_n else ""
            company = clean("".join(c.data for c in p.children if c.tag == "#text"))
        out.append(JobPosting(source="toptalent", external_id=ext, url=url, title=title,
                              company=company, location=loc))
    return out


def parse_detail(html: str, job: JobPosting) -> JobPosting:
    root = parse_html(html)
    ld = ldjson_jobposting(root)
    job = apply_ld(job, ld)
    upd: dict = {}
    if clean(ld.get("title") or ""):
        upd["title"] = clean(ld["title"])
    # Başvuru Toptalent içinde (giriş + "Şimdi Başvur"); firmanın formuna yönlendirme yok.
    if ld or root.find(None, cls="LoginBtn") or root.find(None, id="KvkkApplyBtn"):
        upd["apply_type"] = ApplyType.EASY_APPLY
        upd["apply_url"] = job.url
    tags = list(job.tags)
    kind = EMPLOYMENT.get(str(ld.get("employmentType") or "").upper())
    if kind:
        tags.append(kind)
    if ld.get("validThrough"):
        tags.append(f"son başvuru: {str(ld['validThrough'])[:10]}")
    upd["tags"] = list(dict.fromkeys(tags))
    return job.model_copy(update=upd)


def build_url(src: dict, query: str, location: str, page: int) -> str:
    # `query` seviye listesinin yoludur (collect doldurur). Sayfalama kaydırmayla JS'te: tek sayfa.
    return f"{BASE}/is-ilanlari/{query}" if query else f"{BASE}/is-ilanlari"


SPEC = SiteSpec("toptalent", parse_listing, parse_detail, build_url, require_login=False)


async def collect(src: dict, cfg: dict) -> list[JobPosting]:
    run_src = {**src, "queries": level_paths(src, LEVEL_PATHS), "locations": [""], "max_pages": 1}
    return await run_browser_source(run_src, cfg, SPEC)
