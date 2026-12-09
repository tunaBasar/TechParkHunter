"""İK bulma: LinkedIn işe alım ekibi, şirket sayfasındaki İK unvanlılar, sitedeki İK
mailleri, teknokent tablosundaki mailler. Adres TAHMİN EDİLMEZ (ad.soyad@ yok).

Ayrıştırıcılar saf fonksiyondur (HTML -> kişi listesi), ağsız test edilir."""

from __future__ import annotations

import logging
import re
import sqlite3
from contextlib import asynccontextmanager
from urllib.parse import quote, urljoin, urlparse

from app.jobs.htmlq import Node, parse_html
from app.scraping.contact_finder import _is_plausible_email, email_rank

log = logging.getLogger(__name__)

HIRING_MARKERS = ("meet the hiring team", "işe alım ekibiyle tanışın", "işe alım ekibi")
HR_TITLE = re.compile(
    r"(recruit|talent|human resources|\bhr\b|people (?:partner|operations|&|and|culture|team)|"
    r"insan kaynakları|işe alım|ik uzman|ik müdür|ik yönetici|sourcer|headhunter|staffing)", re.I)
HR_TITLE_CASE = re.compile(r"(?<!\w)(?:İK|IK)(?!\w)")
SKIP_PIECES = re.compile(r"^(?:[·•]|\d+(?:st|nd|rd|th|\.)?|1\.|2\.|3\+?|job poster|iş ilanı sahibi|"
                         r"hiring team|işe alım ekibi|message|mesaj|connect|bağlantı kur|follow|takip et|"
                         r"[·•]?\s*\d+(?:st|nd|rd|th)(?: degree connection)?)$", re.I)
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
SITE_PATHS = ("/", "/kariyer", "/careers", "/career", "/iletisim", "/contact", "/insan-kaynaklari")
PRIVATE_NAMES = {"linkedin member", "linkedin üyesi"}


class LoginWall(RuntimeError):
    """LinkedIn giriş istedi; otomasyon durur."""


def _profile(href: str) -> str:
    m = re.search(r"linkedin\.com/in/([^/?#]+)", href or "") or re.match(r"^/in/([^/?#]+)", href or "")
    return f"https://www.linkedin.com/in/{m.group(1)}/" if m else ""


def _pieces(node: Node) -> list[str]:
    out = []
    for n in node.iter():
        if n.tag == "#text":
            t = re.sub(r"\s+", " ", n.data).strip()
            if t:
                out.append(t)
    return out


def _slugs(node: Node) -> set[str]:
    return {_profile(a.get("href")) for a in node.find_all("a") if _profile(a.get("href"))}


def _card(a: Node) -> Node:
    """Bağlantıyı kapsayan, yalnızca bu kişiyi içeren en geniş düğüm."""
    me = _profile(a.get("href"))
    card = a
    while card.parent is not None and card.parent.tag != "#root":
        if _slugs(card.parent) - {me}:
            break
        card = card.parent
    return card


def _people(root: Node) -> list[dict]:
    seen: dict[str, dict] = {}
    for a in root.find_all("a"):
        url = _profile(a.get("href"))
        if not url or url in seen:
            continue
        pieces = [p for p in _pieces(_card(a)) if not SKIP_PIECES.match(p)]
        if not pieces:
            continue
        name = pieces[0]
        if name.lower() in PRIVATE_NAMES:
            continue
        seen[url] = {"name": name, "title": pieces[1] if len(pieces) > 1 else "", "profile_url": url}
    return list(seen.values())


def is_hr_title(title: str) -> bool:
    return bool(HR_TITLE.search(title or "") or HR_TITLE_CASE.search(title or ""))


def parse_hiring_team(html: str) -> list[dict]:
    """İlan sayfasındaki "Meet the hiring team" bölümündeki kişiler."""
    root = parse_html(html)
    for n in root.iter():
        if n.tag != "#text" or n.data.strip().lower() not in HIRING_MARKERS:
            continue
        sec = n.parent
        while sec is not None and sec.tag != "#root" and not _slugs(sec):
            sec = sec.parent
        if sec is not None and sec.tag != "#root":
            return [{**p, "kind": "hiring_team", "source": "linkedin_job"} for p in _people(sec)]
    return []


def parse_company_people(html: str) -> list[dict]:
    """Şirket sayfasındaki kişilerden yalnızca İK/talent/recruiter unvanlılar."""
    return [{**p, "kind": "company_hr", "source": "linkedin_company"}
            for p in _people(parse_html(html)) if is_hr_title(p["title"])]


def parse_company_link(html: str) -> str:
    for a in parse_html(html).find_all("a"):
        m = re.search(r"linkedin\.com/company/([^/?#]+)", a.get("href")) or re.match(r"^/company/([^/?#]+)", a.get("href"))
        if m:
            return f"https://www.linkedin.com/company/{m.group(1)}/"
    return ""


def parse_site_emails(html: str, website: str = "") -> list[str]:
    """Sayfadaki (mailto ya da düz metin) adresler; satış/destek/admin ve geçersizler elenir."""
    root = parse_html(html)
    found: list[str] = []
    for a in root.find_all("a"):
        href = a.get("href")
        if href.lower().startswith("mailto:"):
            found.append(href[7:].split("?")[0])
    text = " ".join(n.data for n in root.iter() if n.tag == "#text")
    found += EMAIL_RE.findall(text)
    out: list[str] = []
    for e in found:
        e = e.strip().lower().rstrip(".")
        if not EMAIL_RE.fullmatch(e) or e in out or not _is_plausible_email(e):
            continue
        if e.rsplit(".", 1)[-1] in ("png", "jpg", "gif", "svg", "webp"):
            continue
        if email_rank(e) <= 1:
            out.append(e)
    return sorted(out, key=email_rank)


# ---- teknokent tablosu ----

def match_teknokent_company(name: str, db_path: str | None = None) -> dict | None:
    from app.email.checks import name_tokens
    from app.platform.db import default_db_path

    want = set(name_tokens(name))
    if not want:
        return None
    try:
        conn = sqlite3.connect(db_path or default_db_path())
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT id, name, website, contact_email, application_status FROM companies").fetchall()
        conn.close()
    except sqlite3.Error:
        return None
    for r in rows:
        have = set(name_tokens(r["name"]))
        if have and (have == want or have <= want or want <= have):
            return dict(r)
    return None


# ---- ağ ----

async def _http_get(url: str) -> str | None:
    import httpx
    try:
        async with httpx.AsyncClient(timeout=10, follow_redirects=True,
                                     headers={"User-Agent": "Mozilla/5.0"}) as c:
            r = await c.get(url)
            return r.text if r.status_code == 200 else None
    except Exception:
        return None


@asynccontextmanager
async def _default_browser():
    from app.automation.browser import browser_session
    async with browser_session() as ctx:
        yield ctx


async def _visit(page, url: str, br) -> str:
    await page.goto(url, wait_until="domcontentloaded")
    await br.human_pause()
    if await br.is_login_wall(page):
        raise LoginWall("LinkedIn giriş istiyor; Kaynaklar'dan oturum açın.")
    await br.human_scroll(page)
    return await page.content()


async def find_contacts(job, *, browser_factory=None, http_get=None, db_path: str | None = None) -> dict:
    """{"contacts": [...], "notes": [...], "login_wall": bool, "browser_busy": bool}"""
    from app.automation import browser as br

    http_get = http_get or _http_get
    contacts: list[dict] = []
    notes: list[str] = []
    res = {"contacts": contacts, "notes": notes, "login_wall": False, "browser_busy": False}

    tk = match_teknokent_company(job.company, db_path)
    website = (tk or {}).get("website") or ""
    if tk and tk.get("contact_email"):
        contacts.append({"kind": "teknokent_email", "email": tk["contact_email"].lower(), "name": "",
                         "title": "", "website": website, "tk_company_id": tk["id"], "source": "teknokent"})

    from app.live.sites import linkedin_server_enabled

    if "linkedin.com" in (job.url or "") and not linkedin_server_enabled():
        notes.append("LinkedIn İK araması kapalı (sunucuda LinkedIn oturumu yok).")
    elif "linkedin.com" in (job.url or ""):
        factory = browser_factory or _default_browser
        try:
            async with factory() as ctx:
                page = await ctx.new_page()
                try:
                    html = await _visit(page, job.url, br)
                    contacts += parse_hiring_team(html)
                    company_url = parse_company_link(html)
                    if company_url:
                        await br.human_pause(3, 8)
                        people_url = company_url.rstrip("/") + "/people/?keywords=" + quote("recruiter")
                        contacts += parse_company_people(await _visit(page, people_url, br))
                    else:
                        notes.append("Şirketin LinkedIn sayfası ilanda bulunamadı.")
                finally:
                    await page.close()
        except LoginWall as exc:
            res["login_wall"] = True
            notes.append(str(exc))
        except Exception as exc:
            if type(exc).__name__ == "BrowserBusy":
                res["browser_busy"] = True
                notes.append("Tarayıcı meşgul; LinkedIn araması sonra denenecek.")
            else:
                log.exception("LinkedIn İK araması başarısız")
                notes.append(f"LinkedIn araması başarısız: {exc}")

    if website:
        base = website if website.startswith("http") else "https://" + website
        emails: list[str] = []
        for path in SITE_PATHS:
            html = await http_get(urljoin(base.rstrip("/") + "/", path.lstrip("/")))
            if html:
                for e in parse_site_emails(html, base):
                    if e not in emails:
                        emails.append(e)
        for e in sorted(emails, key=email_rank):
            contacts.append({"kind": "site_email", "email": e, "name": "", "title": "", "website": website,
                             "tk_company_id": (tk or {}).get("id", ""), "source": "site"})
    elif not tk:
        notes.append("Şirketin web sitesi bilinmiyor; site mailleri aranmadı.")
    host = urlparse(website).netloc if website else ""
    for c in contacts:
        c.setdefault("email", "")
        c.setdefault("profile_url", "")
        c.setdefault("website", host or website)
        c.setdefault("tk_company_id", (tk or {}).get("id", ""))
    return res
