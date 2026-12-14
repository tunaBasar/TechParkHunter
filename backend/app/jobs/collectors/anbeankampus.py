"""Anbean Kampüs: öğrenci ve yeni mezunlara staj, yeni mezun ve genç yetenek programı ilanları."""

from __future__ import annotations

from urllib.parse import urljoin

from app.jobs.collectors.common import (
    SiteSpec, clean, domain_of, q, run_browser_source,
)
from app.jobs.htmlq import parse_html
from app.jobs.models import ApplyType, JobPosting

BASE = "https://anbeankampus.co"
CLOSED = "başvurular tamamlandı"
ALL = "__all__"  # sorgusuz liste (tüm ilanlar)
PLAN_QUERIES = 3


def parse_listing(html: str, src: dict | None = None) -> list[JobPosting]:
    root = parse_html(html)
    out, seen = [], set()
    for card in root.find_all("div", cls="joblistings-jobItem"):
        btn = card.find("button")
        if btn and CLOSED in clean(btn.text()).lower():
            continue  # süresi geçmiş ilan
        a = card.find("a")
        if not a or not a.get("href"):
            continue
        url = urljoin(BASE, a.get("href"))
        ext = url.split("anbeankampus.co/", 1)[-1].strip("/")
        h = card.find("h6")
        title = clean(h.get("title") or h.text()) if h else ""
        if not title or ext in seen:
            continue
        seen.add(ext)
        company = ""
        for img in card.find_all("img"):
            alt = img.get("alt")
            if alt.endswith(" logo"):
                company = clean(alt[: -len(" logo")])
                break
        tags, deadline = [], ""
        for item in card.find_all("div", cls="mini-eventCard-dateItem"):
            spans = [clean(s.text()) for s in item.find_all("span")]
            if len(spans) >= 2 and spans[0] == "Tür":
                tags.append(spans[1])
            elif len(spans) >= 2 and spans[0] == "Son Başvuru":
                deadline = spans[1]
        if deadline:
            tags.append(f"son başvuru: {deadline}")
        out.append(JobPosting(source="anbeankampus", external_id=ext, url=url, title=title,
                              company=company, tags=tags))
    return out


def parse_detail(html: str, job: JobPosting) -> JobPosting:
    from app.jobs.sources import html_to_text
    from app.jobs.htmlq import to_html

    root = parse_html(html)
    upd: dict = {}
    h1 = root.find("h1")
    if h1 and clean(h1.text()):
        upd["title"] = clean(h1.text())
    body = root.find("div", cls="joblisting-detail-content-text")
    if body:
        text = html_to_text(to_html(body))
        if text:
            upd["description"] = text
    side = root.find("div", cls="companyDetail-rs-infoContainer")
    if side:
        for el in side.find_all("div", cls="companyDetail-rs-infoElement"):
            icon = el.find("i")
            spans = [clean(s.text()) for s in el.find_all("span")]
            icls = icon.get("class") if icon else ""
            if not spans:
                continue
            if "ri-map-pin-line" in icls and not job.location:
                upd["location"] = spans[0]
                if "remote" in spans[0].lower() or "uzaktan" in spans[0].lower():
                    upd["remote"] = True
            elif not icon and not job.company:
                upd["company"] = spans[0]
    # "Hemen Başvur" firmanın ya da program ortağının sayfasına gider; site içiyse Anbean'da kalır.
    apply_a = root.find("a", id="apply-btn")
    href = apply_a.get("href") if apply_a else ""
    if href.startswith("http") and not domain_of(href).endswith("anbeankampus.co"):
        upd["apply_type"] = ApplyType.EXTERNAL
        upd["apply_url"] = href
    elif apply_a:
        upd["apply_type"] = ApplyType.EASY_APPLY
        upd["apply_url"] = urljoin(BASE, href) if href and not href.startswith("#") else job.url
    return job.model_copy(update=upd)


def build_url(src: dict, query: str, location: str, page: int) -> str:
    params = []
    if query and query != ALL:
        params.append(f"search={q(query)}")
    if page:
        params.append(f"page={page + 1}")
    return f"{BASE}/ilanlar/" + ("?" + "&".join(params) if params else "")


SPEC = SiteSpec("anbeankampus", parse_listing, parse_detail, build_url, require_login=False)


def _queries(src: dict) -> list[str]:
    """Kaynağın sorguları; yoksa arama planının anahtar kelimeleri; o da yoksa tüm liste."""
    queries = [x for x in src.get("queries") or [] if str(x).strip()]
    if not queries:
        try:
            from app.jobs.search_plan import get_plan
            queries = list(get_plan().get("keywords") or [])[:PLAN_QUERIES]
        except Exception:  # noqa: BLE001
            queries = []
    return queries or [ALL]


async def collect(src: dict, cfg: dict) -> list[JobPosting]:
    return await run_browser_source({**src, "queries": _queries(src), "locations": [""]}, cfg, SPEC)
