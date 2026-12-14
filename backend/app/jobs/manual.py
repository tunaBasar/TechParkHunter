"""Elle eklenen ilan: URL ya da yapıştırılan metinden JobPosting üretir (source="manual")."""

from __future__ import annotations

import hashlib
import html as html_lib
import re
from typing import Awaitable, Callable, Optional
from urllib.parse import urlparse, urlunparse

from app.alerts.parser import canonical
from app.jobs.collectors import (
    anbeankampus, indeed, jobgether, kariyernet, linkedin, techcareer, toptalent, youthall,
)
from app.jobs.collectors.common import block_reason, clean, ldjson_jobposting
from app.jobs.htmlq import Node, parse_html, to_html
from app.jobs.models import JobPosting

SITE_PARSERS = {"linkedin": linkedin, "indeed": indeed, "kariyernet": kariyernet,
                "youthall": youthall, "jobgether": jobgether, "techcareer": techcareer,
                "toptalent": toptalent, "anbeankampus": anbeankampus}
SITE_HOSTS = {"linkedin.com": "linkedin", "indeed.com": "indeed", "kariyer.net": "kariyernet",
              "youthall.com": "youthall", "jobgether.com": "jobgether", "techcareer.net": "techcareer",
              "toptalent.co": "toptalent", "anbeankampus.co": "anbeankampus"}
MAX_TEXT = 20000


class ManualJobError(Exception):
    """Kullanıcıya gösterilecek Türkçe hata."""


def detect_site(url: str) -> Optional[str]:
    host = urlparse(url).netloc.lower()
    for dom, site in SITE_HOSTS.items():
        if host == dom or host.endswith("." + dom):
            return site
    return None


def normalize_url(url: str) -> str:
    site = detect_site(url)
    if site:
        got = canonical(site, url)
        if got:
            return got[1]
    u = urlparse(url.strip())
    return urlunparse((u.scheme or "https", u.netloc.lower(), u.path.rstrip("/") or "/", "", u.query if site == "indeed" else "", ""))


def external_id_for(url: str, text: str) -> str:
    basis = normalize_url(url) if url else text.strip()
    return hashlib.sha1(basis.encode()).hexdigest()[:16]


def manual_job_id(url: str, text: str = "") -> str:
    return JobPosting(source="manual", external_id=external_id_for(url, text), url=url or "x", title="x").id


def readable_text(markup: str) -> tuple[str, str]:
    """(başlık, ana metin): <article>/<main> varsa onu, yoksa gövdeyi; script/nav/footer atılır."""
    from app.jobs.sources import html_to_text

    root = parse_html(markup)
    title = ""
    og = root.find("meta", property="og:title")
    if og and og.get("content"):
        title = clean(og.get("content"))
    elif root.find("title"):
        title = clean(root.find("title").text())
    ld = ldjson_jobposting(root)
    if ld.get("description"):
        return clean(ld.get("title") or title), html_to_text(html_lib.unescape(ld["description"]))
    main = root.find("article") or root.find("main") or root.find("body") or root
    for n in list(main.iter()):
        if n.tag in ("script", "style", "nav", "footer", "header", "noscript", "svg", "form", "aside"):
            n.children, n.tag = [], "#skip"
    return title, html_to_text(to_html(main))[:MAX_TEXT]


async def default_fetch(url: str, site: Optional[str]) -> str:
    """Bilinen sitelerde tarayıcı (girişli profil varsa o, yoksa profilsiz herkese açık sayfa);
    diğerlerinde düz HTTP."""
    if site:
        from app.automation.browser import anonymous_page, browser_session, session_state
        from app.jobs.collectors.common import _goto

        if session_state(site) == "logged_in":
            async with browser_session() as ctx:
                page = await ctx.new_page()
                return await _goto(page, url)
        async with anonymous_page() as page:
            return await _goto(page, url)
    import httpx
    async with httpx.AsyncClient(follow_redirects=True, timeout=20, headers={
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) Chrome/131 Safari/537.36"}) as c:
        r = await c.get(url)
        r.raise_for_status()
        return r.text


async def build_manual_job(url: str = "", text: str = "", title: str = "", company: str = "",
                           location: str = "",
                           fetch: Callable[[str, Optional[str]], Awaitable[str]] = default_fetch
                           ) -> JobPosting:
    url, text = (url or "").strip(), (text or "").strip()
    if not url and not text:
        raise ManualJobError("URL ya da ilan metni gerekli.")
    if url and not re.match(r"https?://", url):
        raise ManualJobError("Geçersiz URL (http/https ile başlamalı).")
    ext = external_id_for(url, text)
    if text:
        first = next((l.strip() for l in text.splitlines() if l.strip()), "")
        job = JobPosting(source="manual", external_id=ext, url=url, title=title or first[:120] or "İlan",
                         company=company, location=location, description=text[:MAX_TEXT])
        return job
    site = detect_site(url)
    try:
        html = await fetch(url, site)
    except ManualJobError:
        raise
    except Exception as exc:
        from app.jobs.collectors.common import SourceBlocked
        if isinstance(exc, SourceBlocked):
            raise ManualJobError("Site otomasyon erişimini engelledi. İlan metnini yapıştırın.") from exc
        hint = " LinkedIn için giriş yapılmış profil gerekebilir." if site == "linkedin" else ""
        raise ManualJobError(f"İlan sayfası açılamadı.{hint} İlan metnini yapıştırabilirsiniz.") from exc
    if block_reason(html):
        raise ManualJobError("Site otomasyon erişimini engelledi. İlan metnini yapıştırın.")
    norm = normalize_url(url)
    skeleton = JobPosting(source="manual", external_id=ext, url=norm, title=title or "İlan",
                          company=company, location=location)
    parsed = None
    if site:
        got = canonical(site, url)
        mod = SITE_PARSERS[site]
        base = skeleton.model_copy(update={"source": site, "external_id": got[0] if got else ext})
        parsed = mod.parse_detail(html, base)
        # Başlık/şirket ayrıntı sayfasından: JSON-LD ya da sayfa başlığı
        ld = ldjson_jobposting(parse_html(html))
        ptitle = clean(ld.get("title") or "") or readable_text(html)[0]
        parsed = parsed.model_copy(update={
            # Ayrıştırıcı başlığı bulduysa (Techcareer, Toptalent, Anbean) o; değilse sayfa başlığı.
            "title": title or (parsed.title if parsed.title != base.title else "") or ptitle or parsed.title, "source": "manual", "external_id": ext, "url": norm,
            "company": company or parsed.company, "location": location or parsed.location,
            "tags": [*parsed.tags, f"kaynak:{site}"]})
    if parsed is None or len(parsed.description) < 80:
        ptitle, body = readable_text(html)
        if len(body) < 80 and (parsed is None or not parsed.description):
            raise ManualJobError("Sayfadan ilan metni okunamadı (giriş gerekebilir). İlan metnini yapıştırın.")
        base = parsed or skeleton
        parsed = base.model_copy(update={"title": title or ptitle or base.title,
                                         "description": body if len(body) > len(base.description) else base.description})
    return parsed
