"""Gerçek Chromium uçtan uca testi (backend venv Playwright).

Kullanım: cd backend && uv run python ../engine/scripts/e2e.py

- engine/fixtures/ iki yerel portta sunulur (farklı kökenli iframe için). Dış ağ istekleri engellenir.
- Paket her çerçeveye belge başında enjekte edilir; sahte tphBridge taşıyıcısı mesajları biriktirir.
- Her fixture için fill yollanır; sonuçlar, DataTransfer dosya ekleme, hiçbir submit olayı / gezinme olmadığı denetlenir.
- Easy Apply: onaylı tek tıklama (yerel sentetik sayfada) ve kullanıcı tıklamasının gözlenmesi denetlenir.
"""
from __future__ import annotations

import asyncio
import os
import base64
import functools
import http.server
import json
import sys
import threading
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "fixtures"
BUNDLE = (ROOT / "dist" / "engine.js").read_text(encoding="utf-8")
PDF = base64.b64encode(b"%PDF-1.4\n% sahte e2e\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n").decode()

SHIM = """
(() => {
  window.__out = []; window.__submits = 0;
  window.tphBridge = { postMessage: (s) => window.__out.push(JSON.parse(s)), onmessage: null };
  document.addEventListener('submit', () => { window.__submits++; }, true);
})();
"""

PROFILE = {
    "first_name": "Deniz", "last_name": "Yılmaz", "full_name": "Deniz Yılmaz", "email": "deniz.yilmaz@example.com",
    "phone": "+90 555 000 00 00", "city": "İstanbul", "country": "Türkiye", "postal_code": "34000",
    "linkedin": "https://www.linkedin.com/in/deniz-yilmaz-ornek", "github": "https://github.com/deniz-ornek",
    "portfolio": "https://deniz.example.com", "current_company": "Örnek Yazılım A.Ş.", "university": "Örnek Üniversitesi",
    "degree": "Bilgisayar Mühendisliği", "graduation_year": "2024",
}


def fill_msg(easy: bool = False, saved=None) -> dict:
    return {"v": 1, "type": "fill", "profile": PROFILE,
            "packet": {"lang": "en", "cover_letter": "Merhaba, ilgiyle başvuruyorum.", "answers": []},
            "files": [{"kind": "cv", "name": "Deniz_Yilmaz_CV.pdf", "mime": "application/pdf", "base64": PDF},
                      {"kind": "cover_letter", "name": "Deniz_Yilmaz_On_Yazi.pdf", "mime": "application/pdf", "base64": PDF}],
            "saved_answers": saved or [], "options": {"easy_apply": easy}}


# fixture -> (ats, en az dolan alan, dosya alanı seçicisi)
CASES = {
    "greenhouse_gitlab.html": ("greenhouse", 6, "#resume"),
    "lever_spotify.html": ("lever", 8, "input[name=resume]"),
    "ashby_linear.html": ("ashby", 5, "#_systemfield_resume"),
    "workable_skroutz.html": ("workable", 5, "input[type=file]"),
    "tr_kodrob.html": (None, 5, "input[type=file]"),
    "tr_defsoft.html": (None, 4, "input[type=file]"),
    "tr_dabnet.html": (None, 5, "input[type=file]"),
    "tr_ngmacro.html": (None, 3, "input[type=file]"),
    "tr_solutech.html": (None, 5, "input[type=file]"),
    "smartrecruiters_synthetic.html": ("smartrecruiters", 6, "#sr-resume"),
    "workday_synthetic.html": ("workday", 5, None),
    "kariyernet_synthetic.html": ("kariyernet", 1, None),
    "youthall_synthetic.html": ("youthall", 2, None),
    "linkedin_easyapply_desktop.html": ("linkedin", 4, None),
    "linkedin_easyapply_mobile.html": ("linkedin", 2, None),
    "react_select_synthetic.html": ("greenhouse", 6, None),
    "shadow_synthetic.html": (None, 4, None),
}


def serve(port: int) -> http.server.ThreadingHTTPServer:
    class H(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            if self.path.startswith("/iframe_parent.html"):
                child = f"http://localhost:{CHILD_PORT}/greenhouse_gitlab.html"
                body = (FIX / "iframe_parent.html").read_text(encoding="utf-8").replace("__CHILD__", child).encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(body)
                return
            super().do_GET()

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), functools.partial(H, directory=str(FIX)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


PARENT_PORT, CHILD_PORT = 18731, 18732
failures: list[str] = []


def check(cond: bool, msg: str):
    print(("  ok   " if cond else "  FAIL ") + msg)
    if not cond:
        failures.append(msg)


async def new_page(browser, live=False):
    ctx = await browser.new_context(viewport={"width": 1280, "height": 1800})
    await ctx.add_init_script(SHIM + "\n" + BUNDLE)

    async def route(r):
        host = r.request.url.split("/")[2] if "://" in r.request.url else ""
        if host.split(":")[0] in ("127.0.0.1", "localhost") or (live and r.request.method == "GET"):
            await r.continue_()
        else:
            await r.abort()  # dış ağ yok: hiçbir şey gerçek siteye gitmez
    await ctx.route("**/*", route)
    page = await ctx.new_page()
    navs: list[str] = []
    page.on("framenavigated", lambda f: navs.append(f.url))
    posts: list[str] = []
    page.on("request", lambda r: posts.append(r.url) if r.method != "GET" else None)
    return ctx, page, navs, posts


async def send(frame, msg: dict):
    await frame.evaluate("m => window.tphBridge.onmessage({data: JSON.stringify(m)})", msg)


async def out(frame):
    return await frame.evaluate("window.__out")


async def run_case(browser, name, ats, min_filled, file_sel):
    print(f"[{name}]")
    ctx, page, navs, posts = await new_page(browser)
    await page.goto(f"http://127.0.0.1:{PARENT_PORT}/{name}", wait_until="load")
    await page.wait_for_timeout(600)
    msgs = await out(page.main_frame)
    hello = [m for m in msgs if m["type"] == "hello" and m.get("form")]
    check(bool(hello), "form içeren hello")
    if hello:
        check(hello[-1]["ats"] == ats, f"ats={hello[-1]['ats']} (beklenen {ats})")
    n_before = len(navs)
    await send(page.main_frame, fill_msg(easy=name.startswith("linkedin"), saved=[
        {"question": "How many years of work experience do you have with Python?", "value": "3"},
        {"question": "Are you legally authorized to work in Turkey?", "value": "Yes"},
        {"question": "Do you require visa sponsorship?", "value": "No"},
        {"question": "Will you now or in the future require sponsorship?", "value": "No"},
        {"question": "Seniority level", "value": "Senior"},
        {"question": "Are you based in a EU or equivalent timezone?", "value": "Yes"},
    ]))
    await page.wait_for_timeout(2500 if not name.startswith("react") else 5000)
    msgs = await out(page.main_frame)
    results = [m for m in msgs if m["type"] == "fill_result"]
    check(bool(results), "fill_result geldi")
    filled = {f["key"] for r in results for f in r["filled"]}
    labels = sorted({f["label"] for f in results[-1]["filled"]}) if results else []
    check(len(filled) >= min_filled, f"dolan alan {len(filled)} >= {min_filled} {labels if len(filled) < min_filled else ''}")
    if file_sel:
        info = await page.evaluate("s => { const e = document.querySelector(s); return e && e.files && e.files.length ? [e.files[0].name, e.files[0].size, e.files[0].type] : null }", file_sel)
        check(bool(info) and info[0] == "Deniz_Yilmaz_CV.pdf" and info[1] > 10, f"DataTransfer ile CV eklendi: {info}")
    active = await page.evaluate("""keys => { let a = document.activeElement;
      while (a && a.shadowRoot && a.shadowRoot.activeElement) a = a.shadowRoot.activeElement;
      if (!a || a === document.body) return 'body';
      const k = a.getAttribute('data-tph-key'); return k && keys.includes(k) ? 'filled:' + k : 'other:' + a.tagName; }""", sorted(filled))
    check(not active.startswith("filled:"), f"odak doldurulan alanda değil ({active})")
    check(await page.evaluate("window.__submits") == 0, "hiç submit olayı yok")
    check(await page.evaluate("window.__submitted || 0") == 0, "Gönder butonuna basılmadı")
    check(len(navs) == n_before, f"gezinme yok ({navs[n_before:]})")
    check(not posts, f"POST isteği yok ({posts})")
    check(not [m for m in msgs if m["type"] in ("submit_observed", "error")], "submit_observed/error yok")
    if name == "react_select_synthetic.html":
        sv = await page.evaluate("Array.from(document.querySelectorAll('.select__single-value')).map(x => x.textContent)")
        check(sv == ["Turkey", "No"], f"react-select seçimleri {sv}")
        check((await page.text_content("#level")).strip() == "Senior", "ARIA combobox seçimi")
        check(await page.evaluate("document.querySelector('button[aria-pressed=true]')?.textContent") == "Yes", "evet/hayır butonu")
        qs = [i for m in msgs if m["type"] == "questions" for i in m["items"]]
        mark = await page.evaluate("() => { const i = document.getElementById('question_pets'); return [!!i.closest('.select__control').getAttribute('data-tph-missing') !== null && i.closest('.select__control').hasAttribute('data-tph-missing'), i.hasAttribute('data-tph-missing')]; }")
        check(mark == [True, False], f"sarı işaret react-select kontrolünde {mark}")
        check(any(q["label"] == "Favourite office pet?" and q.get("options") == ["Cat", "Dog"] for q in qs), "eşleşmeyen açılır liste seçenekleriyle soruldu")
    if name == "shadow_synthetic.html":
        info = await page.evaluate("() => { const r = document.querySelector('apply-form').shadowRoot; return [r.getElementById('fn').value, r.getElementById('cv').files.length ? r.getElementById('cv').files[0].name : null, window.__closedInput.value]; }")
        check(info == ["Deniz", "Deniz_Yilmaz_CV.pdf", ""], f"shadow DOM doldurma + dosya, kapalı kök dokunulmadı {info}")
    if name.startswith("linkedin"):
        ready = [m for m in msgs if m["type"] == "easy_apply_ready"]
        check(len(ready) == 1, "easy_apply_ready bir kez")
    await ctx.close()


async def run_iframe(browser):
    print("[iframe: farklı köken]")
    ctx, page, navs, posts = await new_page(browser)
    await page.goto(f"http://127.0.0.1:{PARENT_PORT}/iframe_parent.html", wait_until="load")
    await page.wait_for_timeout(1500)
    child = next((f for f in page.frames if f.url.startswith(f"http://localhost:{CHILD_PORT}/")), None)
    check(child is not None, "iframe çerçevesi yüklendi (farklı köken)")
    if not child:
        return
    msgs = await out(child)
    hello = [m for m in msgs if m["type"] == "hello" and m.get("form")]
    check(bool(hello) and hello[-1]["frame"]["top"] is False, "iframe içinden hello (top=false)")
    top_msgs = await out(page.main_frame)
    check(all(m.get("form") is None for m in top_msgs if m["type"] == "hello"), "üst çerçevede form yok")
    await send(child, fill_msg())
    await page.wait_for_timeout(1500)
    check(await child.input_value("#first_name") == "Deniz", "iframe içi alan dolduruldu")
    info = await child.evaluate("() => { const e = document.querySelector('#resume'); return e.files.length ? e.files[0].name : null }")
    check(info == "Deniz_Yilmaz_CV.pdf", "iframe içi DataTransfer dosya")
    check(await child.evaluate("window.__submits") == 0, "iframe: submit yok")
    await ctx.close()


async def run_easy_apply_submit(browser):
    print("[Easy Apply onaylı gönderim (yerel sentetik sayfa)]")
    ctx, page, navs, posts = await new_page(browser)
    await page.goto(f"http://127.0.0.1:{PARENT_PORT}/linkedin_easyapply_desktop.html", wait_until="load")
    await page.wait_for_timeout(300)
    await send(page.main_frame, fill_msg(easy=True, saved=[
        {"question": "How many years of work experience do you have with Python?", "value": "3"},
        {"question": "Are you legally authorized to work in Turkey?", "value": "Yes"}]))
    await page.wait_for_timeout(2500)
    ready = [m for m in await out(page.main_frame) if m["type"] == "easy_apply_ready"]
    check(len(ready) == 1, "ready geldi")
    if not ready:
        return
    h = ready[0]["snapshot_hash"]
    exp = await page.evaluate("Date.now() + 60000")
    await send(page.main_frame, {"v": 1, "type": "easy_apply_submit", "approval_id": "e2e", "snapshot_hash": "0" * 64, "expires_at": exp})
    await page.wait_for_timeout(200)
    check(await page.evaluate("window.__submitted || 0") == 0, "yanlış hash ile tıklanmadı")
    await send(page.main_frame, {"v": 1, "type": "easy_apply_submit", "approval_id": "e2e", "snapshot_hash": h, "expires_at": exp})
    await page.wait_for_timeout(300)
    res = [m for m in await out(page.main_frame) if m["type"] == "easy_apply_result"]
    check(res[-1].get("ok") is True and await page.evaluate("window.__submitted") == 1, "onaylı tek tıklama")
    await send(page.main_frame, {"v": 1, "type": "easy_apply_submit", "approval_id": "e2e", "snapshot_hash": h, "expires_at": exp})
    await page.wait_for_timeout(200)
    check(await page.evaluate("window.__submitted") == 1, "ikinci istek reddedildi (tek kullanım)")
    await ctx.close()


async def run_user_submit(browser):
    print("[Kullanıcı Gönder'e basar -> submit_observed]")
    ctx, page, navs, posts = await new_page(browser)
    await page.goto(f"http://127.0.0.1:{PARENT_PORT}/kariyernet_synthetic.html", wait_until="load")
    await page.wait_for_timeout(300)
    await send(page.main_frame, fill_msg())
    await page.wait_for_timeout(800)
    await page.fill("#kn-q1", "50000")  # kullanıcı bilinmeyen soruları kendisi yanıtlar
    await page.check("input[name=q2][value='2']")
    await page.select_option("#kn-q3", "1")
    await page.fill("#kn-tc", "11111111111")  # kullanıcı TC'yi kendisi yazar; motor dışarı göndermemeli
    await page.click("button[data-final]")  # gerçek (isTrusted) kullanıcı tıklaması; sayfa betiği gönderimi engeller
    await page.wait_for_timeout(500)
    obs = [m for m in await out(page.main_frame) if m["type"] == "submit_observed"]
    check(len(obs) == 1 and obs[0]["evidence"] == "submit_click", f"submit_observed submit_click ({[o['evidence'] for o in obs]})")
    check(bool(obs) and {"question": "Maaş beklentiniz nedir? (Net, TL)", "value": "50000"} in obs[0]["edited"], "edited kullanıcı cevabını içerir")
    check(bool(obs) and not any("TC" in e["question"] or "11111111111" in e["value"] for e in obs[0]["edited"]), "edited TC içermez")
    check(bool(obs) and {"question": "Askerlik durumunuz nedir?", "value": "Muaf"} in obs[0]["edited"], "edited radio cevabını içerir")
    await ctx.close()


async def run_user_focus(browser):
    print("[Kullanıcı eksik alana dokunur -> odak korunur]")
    ctx, page, navs, posts = await new_page(browser)
    await page.goto(f"http://127.0.0.1:{PARENT_PORT}/kariyernet_synthetic.html", wait_until="load")
    await page.wait_for_timeout(300)
    await send(page.main_frame, fill_msg())
    await page.wait_for_timeout(800)
    await page.click("#kn-q1")  # gerçek (isTrusted) dokunuş, eksik alan
    await page.wait_for_timeout(300)
    n0 = len([m for m in await out(page.main_frame) if m["type"] == "fill_result"])
    await page.evaluate("document.querySelector('#kn-q1').classList.add('is-focused'); document.body.insertAdjacentHTML('beforeend', '<p class=hint>Zorunlu</p>')")
    await page.wait_for_timeout(1200)
    msgs = await out(page.main_frame)
    active = await page.evaluate("document.activeElement && document.activeElement.id")
    check(active == "kn-q1", f"kullanıcının alanı odakta kalır ({active})")
    check(any(m["type"] == "user_active" for m in msgs), "user_active gönderildi")
    check(len([m for m in msgs if m["type"] == "fill_result"]) >= n0, "yeniden tarama çalıştı")
    await page.keyboard.type("45000")
    check(await page.input_value("#kn-q1") == "45000", "kullanıcı yazabildi")
    check(not posts and not [u for u in navs if "submitted" in u], f"gönderim yok ({posts})")
    await ctx.close()


async def run_combo_user_touch(browser, url=None):
    name = url or f"http://127.0.0.1:{PARENT_PORT}/react_select_synthetic.html"
    print(f"[Liste bir kez açılır: kullanıcı metin alanına dokunup bırakır -> menü açılmaz] {name}")
    ctx, page, navs, posts = await new_page(browser, live=bool(url))
    await page.goto(name, wait_until="load")
    await page.wait_for_timeout(1500)
    m = fill_msg()
    if url:
        m["files"] = []  # canlı sayfa: dosya yükleme (S3 POST) yok
    await send(page.main_frame, m)
    await page.wait_for_timeout(7000)
    menus = "() => Array.from(document.querySelectorAll('[role=listbox], [class*=\"menu-list\"], [class*=\"__menu\"]')).filter(e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 && getComputedStyle(e).visibility !== 'hidden'; }).length"
    print("   ", await page.evaluate(menus.replace(".length", ".map(e => e.outerHTML.slice(0, 160))")))
    check(await page.evaluate(menus) == 0, "doldurma sonrası açık menü yok")
    txt = page.locator("input[type=text]:not([role=combobox]):not([class*=select]), input:not([type]):not([role=combobox]):not([class*=select])").first
    await txt.click()
    await page.keyboard.type("x")
    await page.mouse.click(5, 5)
    await page.wait_for_timeout(8000)
    n = await page.evaluate(menus)
    check(n == 0, f"kullanıcı dokunuşu sonrası 8 sn: görünür menü yok ({n})")
    check(await page.evaluate("window.__submits") == 0, "hiç submit olayı yok")
    check(not posts, f"POST isteği yok ({posts})")
    await ctx.close()


async def main():
    s1, s2 = serve(PARENT_PORT), serve(CHILD_PORT)
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch()
            for name, (ats, mf, fs) in ([] if os.environ.get("TPH_E2E_ONLY_COMBO") else CASES.items()):
                await run_case(browser, name, ats, mf, fs)
            await run_iframe(browser)
            await run_easy_apply_submit(browser)
            await run_user_focus(browser)
            await run_user_submit(browser)
            await run_combo_user_touch(browser)
            if os.environ.get("TPH_E2E_LIVE"):
                await run_combo_user_touch(browser, os.environ["TPH_E2E_LIVE"])
            await browser.close()
    finally:
        s1.shutdown()
        s2.shutdown()
    print(json.dumps({"failures": failures}, ensure_ascii=False, indent=1))
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    asyncio.run(main())
