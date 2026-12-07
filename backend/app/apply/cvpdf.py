"""Paket CV'si (yapılandırılmış JSON) -> tek sayfa ATS dostu PDF.

Görünüm `app.cv.render.render_html` ile aynıdır. Sığmazsa önce yazı küçülür,
sonra en uzun girdilerin son maddeleri sırayla çıkarılır.
"""

from __future__ import annotations

import copy
from urllib.parse import unquote
from pathlib import Path

from app.apply.applicant import full_name
from app.cv.inventory import CvDocument, Entry
from app.cv.render import PAGE_HEIGHT_PX, USABLE_HEIGHT_PX, render_html


def _strip_scheme(url: str) -> str:
    u = (url or "").strip()
    for p in ("https://", "http://"):
        if u.startswith(p):
            u = u[len(p):]
    return u.rstrip("/")


def build_document(cv: dict, applicant: dict, lang: str) -> CvDocument:
    a = applicant or {}
    links = []
    for label, key in (("LinkedIn", "linkedin"), ("GitHub", "github")):
        if a.get(key):
            t = _strip_scheme(a[key])
            # görünen metin okunur (ör. ba%C5%9Far -> başar), bağlantı hedefi aynen kalır
            links.append({"label": label, "text": unquote(t), "url": "https://" + t})
    person = {"name": (a.get("cv_display_name") or "").strip() or full_name(a) or "", "email": a.get("email", ""), "phone": a.get("phone", ""),
              "location": ", ".join(x for x in (a.get("city"), a.get("country")) if x),
              "website": _strip_scheme(a.get("portfolio", "")), "links": links, "availability": None}
    exp = [Entry(title=" | ".join(x for x in (e.get("title"), e.get("org")) if x), dates=e.get("dates", ""),
                 bullets=[(f"e{i}.{j}", b) for j, b in enumerate(e.get("bullets") or [])])
           for i, e in enumerate(cv.get("experience") or [])]
    proj = [Entry(title=e.get("name", ""), dates=e.get("dates", ""), link=_strip_scheme(e.get("link", "")),
                  subtitle=e.get("tech", ""), bullets=[(f"p{i}.{j}", b) for j, b in enumerate(e.get("bullets") or [])])
            for i, e in enumerate(cv.get("projects") or [])]
    edu = [Entry(title=" | ".join(x for x in (e.get("school"), e.get("degree")) if x), dates=e.get("dates", ""),
                 subtitle=e.get("note", "")) for e in cv.get("education") or []]
    skills = [(g.get("group", ""), list(g.get("items") or [])) for g in cv.get("skills") or []]
    extras = [(x.get("label", ""), x.get("text", ""), "") for x in cv.get("extras") or []]
    return CvDocument(lang=lang, person=person, headline=cv.get("headline", ""), summary=cv.get("summary", ""),
                      education=edu, experience=exp, projects=proj, other_projects=[], skills=skills,
                      extras=extras, selection={})


def _trim_once(cv: dict) -> bool:
    """En çok maddeli girdinin son maddesini çıkarır (en az 1 madde kalır)."""
    best, n = None, 1
    for sec in ("projects", "experience"):
        for e in cv.get(sec) or []:
            if len(e.get("bullets") or []) > n:
                best, n = e, len(e["bullets"])
    if best is None:
        return False
    best["bullets"] = best["bullets"][:-1]
    return True


async def render_packet_pdf(cv: dict, applicant: dict, lang: str, out_path: Path) -> dict:
    from playwright.async_api import async_playwright

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    work = copy.deepcopy(cv)
    info: dict = {}
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        try:
            page = await browser.new_page(viewport={"width": 794, "height": PAGE_HEIGHT_PX})
            await page.emulate_media(media="print")
            trimmed = 0
            while True:
                fitted = False
                for size in (9.6, 9.3, 9.0, 8.7):
                    doc = build_document(work, applicant, lang)
                    await page.set_content(render_html(doc, size), wait_until="load")
                    await page.evaluate("document.fonts.ready")
                    h = await page.evaluate("document.querySelector('.page').getBoundingClientRect().height")
                    info = {"font_size": size, "height_px": round(h), "trimmed": trimmed}
                    if h <= USABLE_HEIGHT_PX:
                        fitted = True
                        break
                if fitted or not _trim_once(work):
                    break
                trimmed += 1
            await page.pdf(path=str(out_path), format="A4", print_background=True, prefer_css_page_size=True)
            info["fits_one_page"] = info.get("height_px", 0) <= USABLE_HEIGHT_PX
        finally:
            await browser.close()
    return info
