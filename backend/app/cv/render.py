"""CvDocument -> tek sayfalık, ATS dostu PDF.

Mevcut CV.pdf'in görünümü (Carlito yazı tipi, kırmızı bölüm başlıkları, tek
sütun) HTML/CSS ile yeniden kurulur ve Playwright'ın Chromium'u ile PDF'e
basılır. Tek sütun, gerçek metin, standart bölüm başlıkları ve tablo/görsel
olmaması ATS ayrıştırıcılarının CV'yi doğru okuması için önemlidir.

Sayfaya sığmazsa en az ilgili opsiyonel maddeler sırayla çıkarılır
(`tailor(budget_trim=n)`), gerekirse yazı boyutu biraz küçültülür.
"""

from __future__ import annotations

import base64
import html
from functools import lru_cache
from pathlib import Path

from playwright.async_api import async_playwright

from app.cv.inventory import CvDocument, _t, tailor

FONTS_DIR = Path(__file__).parent / "fonts"
ACCENT = "#B3261E"
LINK = "#1F4E9C"

# A4 yüksekliği (96 dpi) eksi üst/alt kenar boşlukları. Sayfa genişliği CSS'te
# yazdırılabilir alana sabitlenir ki ölçüm ile baskı aynı olsun.
PAGE_HEIGHT_PX = 1122
MARGIN_MM = 11
SIDE_MARGIN_MM = 13
USABLE_HEIGHT_PX = PAGE_HEIGHT_PX - int(2 * MARGIN_MM * 96 / 25.4) - 4


def _e(text: str) -> str:
    return html.escape(text or "")


def _font_faces() -> str:
    return _font_faces_cached()


@lru_cache
def _font_faces_cached() -> str:
    # Yazı tipleri data URI olarak gömülür; set_content() ile açılan sayfa
    # file:// kaynaklarını yükleyemeyebilir.
    faces = []
    for style, weight, file in (("normal", 400, "Carlito-Regular.ttf"),
                                ("normal", 700, "Carlito-Bold.ttf"),
                                ("italic", 400, "Carlito-Italic.ttf")):
        path = FONTS_DIR / file
        if path.exists():
            data = base64.b64encode(path.read_bytes()).decode()
            faces.append(f"@font-face {{ font-family: 'CVFont'; font-style: {style}; "
                         f"font-weight: {weight}; src: url(data:font/ttf;base64,{data}) format('truetype'); }}")
    return "\n".join(faces)


def render_html(doc: CvDocument, font_size_pt: float = 9.6) -> str:
    t = doc.section_titles()
    p = doc.person

    def link(text: str, url: str) -> str:
        return f'<a href="{_e(url)}">{_e(text)}</a>'

    def entry(e, italic_subtitle: bool = True) -> str:
        out = [f'<div class="entry"><div class="row"><span class="etitle">{_e(e.title)}</span>'
               f'<span class="dates">{_e(e.dates)}</span></div>']
        if e.link:
            out.append(f'<div class="sub">{link(e.link, "https://" + e.link)}</div>')
        if e.subtitle:
            out.append(f'<div class="sub{" it" if italic_subtitle else ""}">{_e(e.subtitle)}</div>')
        if e.bullets:
            out.append("<ul>" + "".join(f"<li>{_e(b)}</li>" for _, b in e.bullets) + "</ul>")
        out.append("</div>")
        return "".join(out)

    contact = " | ".join([
        _e(p["email"]), _e(p["phone"]), _e(p["location"]),
        link(p.get("website", ""), "https://" + p.get("website", "")),
    ])
    links = " | ".join(f"<b>{_e(x['label'])}:</b> {link(x['text'], x['url'])}" for x in p.get("links", []))
    availability = _t(p.get("availability"), doc.lang) or ""

    skills_html = "".join(
        f"<div class='skill'><b>{_e(name)}:</b> {_e(', '.join(items))}</div>" for name, items in doc.skills
    )
    extras_html = "".join(
        f"<div class='skill'><b>{_e(label)}:</b> "
        f"{link(text, url) if url else _e(text)}</div>"
        for label, text, url in doc.extras
    )
    other_html = (f"<div class='skill'><b>{_e(t['other'])}:</b> {_e(' · '.join(doc.other_projects))}</div>"
                  if doc.other_projects else "")

    return f"""<!doctype html>
<html lang="{doc.lang}"><head><meta charset="utf-8"><title>{_e(p['name'])} CV</title>
<style>
{_font_faces()}
@page {{ size: A4; margin: {MARGIN_MM}mm {SIDE_MARGIN_MM}mm; }}
* {{ box-sizing: border-box; }}
html, body {{ margin: 0; padding: 0; }}
.page {{ width: {210 - 2 * SIDE_MARGIN_MM}mm; }}
body {{ font-family: 'CVFont', Carlito, Calibri, 'Liberation Sans', Arial, sans-serif;
        font-size: {font_size_pt}pt; line-height: 1.22; color: #111; }}
a {{ color: {LINK}; text-decoration: underline; }}
h1 {{ font-size: {font_size_pt * 2.2:.1f}pt; color: {ACCENT}; margin: 0 0 1pt 0; font-weight: 700; }}
.headline {{ font-style: italic; font-size: {font_size_pt * 1.12:.1f}pt; margin-bottom: 2pt; }}
.line {{ margin: 0.5pt 0; }}
.avail {{ font-weight: 700; }}
h2 {{ font-size: {font_size_pt * 1.25:.1f}pt; color: {ACCENT}; margin: 5pt 0 2pt 0;
      border-bottom: 1px solid {ACCENT}; padding-bottom: 1pt; font-weight: 700; }}
.entry {{ margin: 0 0 2.5pt 0; }}
.row {{ display: flex; justify-content: space-between; gap: 8pt; }}
.etitle {{ font-weight: 700; }}
.dates {{ color: #444; white-space: nowrap; }}
.sub {{ margin: 0; }}
.it {{ font-style: italic; color: #333; }}
ul {{ margin: 1pt 0 0 0; padding-left: 13pt; }}
li {{ margin: 0 0 0.6pt 0; }}
.skill {{ margin: 0.6pt 0; }}
p {{ margin: 0; }}
</style></head>
<body><div class="page">
<h1>{_e(p['name'])}</h1>
<div class="headline">{_e(doc.headline)}</div>
<div class="line">{contact}</div>
<div class="line">{links}</div>
<div class="line avail">{_e(availability)}</div>
<h2>{_e(t['summary'])}</h2><p>{_e(doc.summary)}</p>
<h2>{_e(t['education'])}</h2>{''.join(entry(e) for e in doc.education)}
<h2>{_e(t['experience'])}</h2>{''.join(entry(e) for e in doc.experience)}
<h2>{_e(t['projects'])}</h2>{''.join(entry(e) for e in doc.projects)}{other_html}
<h2>{_e(t['skills'])}</h2>{skills_html}{extras_html}
</div></body></html>"""


async def render_pdf(
    inv: dict,
    out_path: Path,
    job_text: str = "",
    lang: str = "tr",
    overrides: dict | None = None,
) -> tuple[CvDocument, dict]:
    """İlana özel CV'yi tek sayfa olacak şekilde PDF'e basar.

    Dönüş: (kullanılan CvDocument, {"trimmed": n, "font_size": pt, "height_px": h}).
    """
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        try:
            page = await browser.new_page(viewport={"width": 794, "height": PAGE_HEIGHT_PX})
            await page.emulate_media(media="print")
            doc, info = None, {}
            for font_size in (9.6, 9.3, 9.0):
                for trim in range(0, 12):
                    doc = tailor(inv, job_text, lang, overrides=overrides, budget_trim=trim)
                    await page.set_content(render_html(doc, font_size), wait_until="load")
                    await page.evaluate("document.fonts.ready")
                    height = await page.evaluate(
                        "document.querySelector('.page').getBoundingClientRect().height")
                    info = {"trimmed": trim, "font_size": font_size, "height_px": round(height)}
                    if height <= USABLE_HEIGHT_PX:
                        break
                    if overrides and overrides.get("bullets"):
                        break  # Claude'un seçimini kesmeyelim; yazıyı küçültmeyi dene.
                if info.get("height_px", 0) <= USABLE_HEIGHT_PX:
                    break
            await page.pdf(path=str(out_path), format="A4", print_background=True,
                           prefer_css_page_size=True)
            info["fits_one_page"] = info.get("height_px", 0) <= USABLE_HEIGHT_PX
            return doc, info
        finally:
            await browser.close()
