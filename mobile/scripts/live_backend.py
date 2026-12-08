"""live_check.py için backend başlatıcı: gerçek app.main:app, yalnızca test ortamı ayarları.

- Canlı tarayıcı headless.
- `linkedin` giriş adresi yerel fixture'a yönlendirilir (gerçek siteye gidilmez).
- /__check/target ve /__check/page: sayfadaki öğe konumu ve tıklama/değer durumu (yalnızca denetim).
"""
import os
import sys

import uvicorn

from app.live import sessions
from app.main import app

sessions.HEADLESS = True
sessions.LOGIN_URLS["linkedin"] = os.environ["LIVE_CHECK_FIXTURE"]

INIT = """
window.__taps = [];
document.addEventListener('click', e => window.__taps.push({x: e.clientX, y: e.clientY, id: e.target.id || e.target.tagName}), true);
"""


def _page(sid: str):
    s = sessions.manager.get(sid)
    if not s or not s.page:
        raise RuntimeError("oturum yok")
    return s.page


@app.get("/__check/target/{sid}/{el}")
async def check_target(sid: str, el: str):
    page = _page(sid)
    await page.evaluate("() => { if (!window.__taps) {" + INIT + "} }")
    return await page.evaluate("""(id) => { const r = document.getElementById(id).getBoundingClientRect();
        return {x: r.x, y: r.y, w: r.width, h: r.height, vw: innerWidth, vh: innerHeight}; }""", el)


@app.get("/__check/page/{sid}")
async def check_page(sid: str):
    page = _page(sid)
    return await page.evaluate("""() => ({taps: window.__taps || [], submitClicks: window.__submitClicks || 0,
        focused: document.activeElement && document.activeElement.id,
        first_name: document.getElementById('first_name').value, scrollY: scrollY})""")


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[1]), log_level="warning")
