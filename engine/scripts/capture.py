"""Herkese açık başvuru formunu headless Chromium ile açıp temizlenmiş DOM'u fixture olarak kaydeder.

Giriş yapmaz, hiçbir butona basmaz, form göndermez. Yalnız sayfa yüklenir, (gerekirse) bekler ve DOM alınır.
Kullanım: cd backend && uv run python ../engine/scripts/capture.py <ad> <url> [bekleme_ms]
"""
import asyncio
import datetime
import re
import sys
from pathlib import Path

from playwright.async_api import async_playwright

OUT = Path(__file__).resolve().parent.parent / "fixtures"

CLEAN_JS = """() => {
  document.querySelectorAll('script, noscript, iframe[src*="recaptcha"], link[rel=preload], link[rel=modulepreload], link[rel=prefetch]').forEach(n => n.remove());
  for (const el of document.querySelectorAll('*')) {
    for (const a of Array.from(el.attributes)) if (/^on/i.test(a.name)) el.removeAttribute(a.name);
  }
  // Form alanlarında sayfanın koyduğu değerler (ör. gizli belirteçler) temizlenir.
  document.querySelectorAll('input[type=hidden]').forEach(n => n.setAttribute('value', ''));
  return '<!doctype html>\\n' + document.documentElement.outerHTML;
}"""


async def capture(name: str, url: str, wait_ms: int = 4000) -> Path:
    async with async_playwright() as p:
        b = await p.chromium.launch()
        ctx = await b.new_context(locale="en-US", viewport={"width": 1280, "height": 1800})
        page = await ctx.new_page()
        await page.goto(url, wait_until="domcontentloaded", timeout=45000)
        await page.wait_for_timeout(wait_ms)
        html = await page.evaluate(CLEAN_JS)
        await b.close()
    stamp = datetime.date.today().isoformat()
    head = f"<!-- tph-fixture: source={url} captured={stamp} public=yes login=no -->\n"
    html = re.sub(r"<!doctype html>\n", "<!doctype html>\n" + head, html, count=1)
    path = OUT / f"{name}.html"
    path.write_text(html, encoding="utf-8")
    return path


if __name__ == "__main__":
    n, u = sys.argv[1], sys.argv[2]
    w = int(sys.argv[3]) if len(sys.argv) > 3 else 4000
    pth = asyncio.run(capture(n, u, w))
    print(pth, pth.stat().st_size)
