"""Kariyer.net. Anonim erişim captcha ile engelleniyor; yalnızca girişli profille
çalışır. Sınıf adları sık değiştiği için ayrıştırıcı sınıfa değil `/is-ilani/`
bağlantı kalıbına ve sınıf adındaki ipuçlarına (company, location) dayanır.
Gerçek HTML ile doğrulanamadı; fixture sentetiktir."""

from __future__ import annotations

import re
from urllib.parse import urljoin

from app.ats.engine import fold
from app.jobs.collectors.common import (
    SiteSpec, apply_ld, clean, ldjson_jobposting, q, run_browser_source,
)
from app.jobs.htmlq import Node, parse_html, to_html
from app.jobs.models import ApplyType, JobPosting

BASE = "https://www.kariyer.net"
LINK_RE = re.compile(r"/is-ilani/[^?#]*?-(\d{5,})(?:[/?#]|$)")


def _hint(card: Node, word: str) -> str:
    for n in card.iter():
        if n.tag != "#text" and any(word in c.lower() for c in n.classes):
            t = clean(n.text())
            if t:
                return t
    return ""


def parse_listing(html: str, src: dict | None = None) -> list[JobPosting]:
    root = parse_html(html)
    out, seen = [], set()
    for a in root.find_all("a", href=LINK_RE):
        m = LINK_RE.search(a.get("href"))
        jid = m.group(1)
        if jid in seen:
            continue
        card = a
        while card.parent is not None and len(
                {LINK_RE.search(x.get("href")).group(1)
                 for x in card.parent.find_all("a", href=LINK_RE)}) == 1 and card.parent.tag not in ("body", "#root"):
            card = card.parent
        title = clean(a.get("title") or (a.find(None, cls="title") or a).text()) \
            if (a.get("title") or a.text()) else ""
        if not title:
            h = card.find("h3") or card.find("h2")
            title = clean(h.text()) if h else ""
        if not title:
            continue
        seen.add(jid)
        out.append(JobPosting(
            source="kariyernet", external_id=jid, url=urljoin(BASE, a.get("href").split("?")[0]),
            title=title, company=_hint(card, "company"), location=_hint(card, "location"),
            apply_type=ApplyType.EASY_APPLY,
        ))
    return out


def parse_detail(html: str, job: JobPosting) -> JobPosting:
    root = parse_html(html)
    job = apply_ld(job, ldjson_jobposting(root))
    upd: dict = {}
    if len(job.description) < 80:
        n = root.find(None, cls="job-detail-content") or root.find(None, cls="job-description")
        if n:
            from app.jobs.sources import html_to_text
            upd["description"] = html_to_text(to_html(n))
    ext = next((a for a in root.find_all("a") if re.search(r"şirket(in)? sitesinden başvur|firma sitesinden", a.text(), re.I)
                and a.get("href").startswith("http")), None)
    if ext:
        upd["apply_type"], upd["apply_url"] = ApplyType.EXTERNAL, ext.get("href")
    else:
        upd["apply_type"], upd["apply_url"] = ApplyType.EASY_APPLY, job.url
    return job.model_copy(update=upd)


def build_url(src: dict, query: str, location: str, page: int) -> str:
    path = f"/is-ilanlari/{fold(location).replace(' ', '-')}" if location else "/is-ilanlari"
    url = f"{BASE}{path}?kw={q(query)}"
    return url + (f"&pn={page + 1}" if page else "")


SPEC = SiteSpec("kariyernet", parse_listing, parse_detail, build_url, require_login=True)


async def collect(src: dict, cfg: dict) -> list[JobPosting]:
    return await run_browser_source(src, cfg, SPEC)
