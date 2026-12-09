"""Eklentinin gerçek Chromium uçtan uca testi (backend venv Playwright).

Kullanım:
  cd extension && TPH_E2E=1 npx wxt build          # .output-e2e (tüm site izni baştan verilmiş test derlemesi)
  cd ../backend && uv run python ../extension/scripts/e2e.py [--greenhouse URL]

- Yerel backend scratch veriyle başlar (/home/basar/.jcode/scratch/ext, AUTH_REQUIRED=true). İlk kullanıcı API ile kurulur,
  başvuran bilgileri ve bir ilan yazılır. Gerçek veriye dokunulmaz.
- Eklenti paketlenmemiş yüklenir (persistent context, --load-extension). Yan panel sayfası ayrı sekmede `?tab=<id>` ile açılır.
- Giriş yan panel formundan yapılır. engine/fixtures iki yerel portta sunulur (farklı kökenli iframe). Her fixture'da panelde
  "Doldur"a basılır; alanların dolduğu, hiçbir submit olayı, POST ya da gezinme olmadığı denetlenir.
- "Aç ve doldur": ilan detayından yeni sekme açılır, fill-context yükü (paket cevapları, ön yazı) panelde görünür.
- --greenhouse: herkese açık gerçek bir Greenhouse formu açılır, bilinen alan adı içerik betiğiyle motor kendiliğinden
  kurulur, "Doldur" ile doldurulur. Gönderilmez: o sekmede POST istekleri engellenir ve sayılır.
"""
from __future__ import annotations

import argparse
import asyncio
import functools
import http.server
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[2]
EXT = ROOT / "extension" / ".output-e2e" / "chrome-mv3"
FIX = ROOT / "engine" / "fixtures"
SCRATCH = Path("/home/basar/.jcode/scratch/ext")
SHOTS = SCRATCH / "shots"
API_PORT, PARENT_PORT, CHILD_PORT = 18800, 18741, 18742
API = f"http://127.0.0.1:{API_PORT}"
EMAIL, PASSWORD = "deniz@example.com", "e2e-sifre-123"

APPLICANT = {
    "first_name": "Deniz", "last_name": "Yılmaz", "email": "deniz.yilmaz@example.com", "phone": "+90 555 000 00 00",
    "city": "İstanbul", "country": "Türkiye", "postal_code": "34000",
    "linkedin": "https://www.linkedin.com/in/deniz-yilmaz-ornek", "github": "https://github.com/deniz-ornek",
    "portfolio": "https://deniz.example.com", "current_company": "Örnek Yazılım A.Ş.", "university": "Örnek Üniversitesi",
    "degree": "Bilgisayar Mühendisliği", "graduation_year": "2024",
}

# fixture -> en az dolan alan
CASES = {
    "greenhouse_gitlab.html": 6,
    "lever_spotify.html": 6,
    "ashby_linear.html": 4,
    "workable_skroutz.html": 4,
    "tr_kodrob.html": 4,
    "iframe_parent.html": 6,  # farklı kökenli iframe içinde Greenhouse formu
}

failures: list[str] = []


def check(cond: bool, msg: str):
    print(("  ok   " if cond else "  FAIL ") + msg, flush=True)
    if not cond:
        failures.append(msg)


def serve(port: int):
    class H(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):  # gönderim olursa yakalansın
            H.posts.append(self.path)
            self.send_response(405)
            self.end_headers()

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
    H.posts = []
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), functools.partial(H, directory=str(FIX)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, H.posts


def http_json(method: str, path: str, body=None, token: str | None = None):
    req = urllib.request.Request(f"{API}{path}", method=method, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"null")


def start_backend():
    data = SCRATCH / "data"
    if data.exists():
        shutil.rmtree(data)
    data.mkdir(parents=True)
    for f in SCRATCH.glob("tph*.db*"):
        f.unlink()
    env = {**os.environ, "DATA_DIR": str(data), "DATABASE_URL": str(SCRATCH / "tph.db"), "AUTH_REQUIRED": "true",
           "TPH_SETUP_CODE": "e2e-kur", "ALLOWED_ORIGINS": "http://localhost:5173", "BROWSER_PROFILE_DIR": str(data / "bp"),
           "CV_PATH": str(SCRATCH / "yok.pdf"), "CV_INVENTORY_PATH": str(data / "inv.yaml"),
           "PYTHONPATH": str(ROOT / "backend")}
    log = open(SCRATCH / "backend.log", "w")
    # cwd scratch: backend/.env okunmaz.
    p = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(API_PORT), "--host", "127.0.0.1"],
                         cwd=SCRATCH, env=env, stdout=log, stderr=subprocess.STDOUT)
    for _ in range(120):
        try:
            socket.create_connection(("127.0.0.1", API_PORT), timeout=0.5).close()
            break
        except OSError:
            time.sleep(0.5)
    return p


def seed() -> tuple[str, str]:
    st, r = http_json("POST", "/api/auth/setup", {"setup_code": "e2e-kur", "email": EMAIL, "name": "Deniz", "password": PASSWORD})
    check(st == 200, f"ilk kullanıcı kuruldu ({st})")
    token = r["token"]
    st, _ = http_json("PUT", "/api/applicant", {"values": APPLICANT}, token)
    check(st == 200, f"başvuran bilgileri yazıldı ({st})")
    url = f"http://127.0.0.1:{PARENT_PORT}/lever_spotify.html"
    st, r = http_json("POST", "/api/jobs/manual", {"url": url, "title": "Backend Engineer", "company": "Spotify",
                                                   "text": "Backend Engineer. Python, Go, dağıtık sistemler. İstanbul ya da uzaktan."}, token)
    check(st == 200 and r and r.get("id"), f"ilan eklendi ({st})")
    job_id = (r or {}).get("id", "")
    st, _ = http_json("POST", "/api/fill/saved-answers", {"items": [{"question": "Çalışma şekli", "value": "Hibrit"}]}, token)
    check(st == 200, f"kayıtlı cevap eklendi ({st})")
    return token, job_id


async def shot(page, name: str):
    await page.screenshot(path=str(SHOTS / f"{name}.png"), full_page=True)


async def tab_id(panel, url_prefix: str) -> int:
    return await panel.evaluate("p => chrome.tabs.query({}).then(ts => ts.find(t => (t.url||'').startsWith(p)).id)", url_prefix)


async def form_values(page):
    vals = []
    for f in page.frames:
        try:
            vals += await f.evaluate("""() => [...document.querySelectorAll('input:not([type=hidden]):not([type=file]):not([type=checkbox]):not([type=radio]), textarea')]
                .map(e => e.value).filter(Boolean)""")
        except Exception:
            pass
    return vals


async def files_attached(page) -> int:
    n = 0
    for f in page.frames:
        try:
            n += await f.evaluate("() => [...document.querySelectorAll('input[type=file]')].filter(e => e.files && e.files.length).length")
        except Exception:
            pass
    return n


SUBMIT_SPY = """
window.__submits = 0;
document.addEventListener('submit', () => { window.__submits++; }, true);
"""


async def submits(page) -> int:
    n = 0
    for f in page.frames:
        try:
            n += await f.evaluate("() => window.__submits || 0")
        except Exception:
            pass
    return n


async def panel_page(ctx, ext_id: str, tid: int | None):
    p = await ctx.new_page()
    await p.set_viewport_size({"width": 400, "height": 900})
    await p.goto(f"chrome-extension://{ext_id}/sidepanel.html" + (f"?tab={tid}" if tid else ""))
    return p


async def main(greenhouse: str | None):
    SHOTS.mkdir(parents=True, exist_ok=True)
    if not (EXT / "manifest.json").exists():
        sys.exit("Önce: cd extension && TPH_E2E=1 npx wxt build")
    _, parent_posts = serve(PARENT_PORT)
    _, child_posts = serve(CHILD_PORT)
    be = start_backend()
    try:
        token, job_id = seed()
        user_dir = SCRATCH / "chrome-profile"
        shutil.rmtree(user_dir, ignore_errors=True)
        async with async_playwright() as pw:
            ctx = await pw.chromium.launch_persistent_context(
                str(user_dir), channel="chromium", headless=True,
                args=[f"--disable-extensions-except={EXT}", f"--load-extension={EXT}"],
                viewport={"width": 1280, "height": 1400})
            await ctx.add_init_script(SUBMIT_SPY)
            sw = ctx.service_workers[0] if ctx.service_workers else await ctx.wait_for_event("serviceworker", timeout=15000)
            ext_id = sw.url.split("/")[2]
            print(f"eklenti yüklendi: {ext_id}")
            manifest = await sw.evaluate("chrome.runtime.getManifest()")
            check(manifest["manifest_version"] == 3 and "side_panel" in manifest, "MV3 manifest ve side_panel")

            # --- giriş ----------------------------------------------------------------------------------
            print("[giriş]")
            panel = await panel_page(ctx, ext_id, None)
            await panel.wait_for_selector("input[name=server]")
            check(await panel.input_value("input[name=server]") == "https://82-70-229-159.sslip.io", "varsayılan sunucu adresi")
            await shot(panel, "01_giris")
            await panel.fill("input[name=server]", API)
            await panel.fill("input[name=email]", EMAIL)
            await panel.fill("input[name=password]", "yanlis-sifre")
            await panel.click("button[type=submit]")
            await panel.wait_for_selector(".note.err")
            check("hatalı" in (await panel.inner_text(".note.err")), "yanlış şifre mesajı")
            await panel.fill("input[name=password]", PASSWORD)
            await panel.click("button[type=submit]")
            await panel.wait_for_selector("text=Çıkış", timeout=10000)
            stored = await panel.evaluate("chrome.storage.local.get('tph_session').then(r => r.tph_session)")
            check(bool(stored.get("token")) and stored.get("server") == API, "belirteç chrome.storage.local'da")

            # --- akış ve ilan detayı ----------------------------------------------------------------------
            print("[akış]")
            await panel.click("role=tab[name='Akış']")
            await panel.wait_for_selector(".item", timeout=10000)
            check("Backend Engineer" in await panel.inner_text(".list"), "akışta ilan görünüyor")
            await shot(panel, "02_akis")
            await panel.click(".item")
            await panel.wait_for_selector("text=Aç ve doldur")
            await shot(panel, "03_ilan")
            await panel.close()

            # --- fixture'lar: Doldur ----------------------------------------------------------------------
            for name, min_filled in CASES.items():
                print(f"[{name}]")
                page = await ctx.new_page()
                navs: list[str] = []
                page.on("framenavigated", lambda f, navs=navs: navs.append(f.url))
                await page.goto(f"http://127.0.0.1:{PARENT_PORT}/{name}", wait_until="load")
                await page.wait_for_timeout(300)
                nav0 = len(navs)
                panel = await panel_page(ctx, ext_id, None)
                tid = await tab_id(panel, f"http://127.0.0.1:{PARENT_PORT}/{name}")
                await panel.goto(f"chrome-extension://{ext_id}/sidepanel.html?tab={tid}")
                await panel.click("button:has-text('Doldur')")
                try:
                    await panel.wait_for_function("() => Number(document.querySelector('[data-testid=filled-count]')?.textContent || 0) > 0", timeout=15000)
                except Exception:
                    pass
                await page.wait_for_timeout(1500)
                filled = int(await panel.inner_text("[data-testid=filled-count]") or 0) if await panel.query_selector("[data-testid=filled-count]") else 0
                vals = await form_values(page)
                check(filled >= min_filled, f"panelde dolan alan {filled} >= {min_filled}")
                check("Deniz" in vals or "Deniz Yılmaz" in vals, "sayfada ad alanı dolu")
                check(any("deniz.yilmaz@example.com" == v for v in vals), "sayfada e-posta dolu")
                if name == "iframe_parent.html":
                    child = [f for f in page.frames if f.url.startswith(f"http://localhost:{CHILD_PORT}")]
                    cv = await child[0].evaluate("() => [...document.querySelectorAll('input')].map(e=>e.value).filter(Boolean)") if child else []
                    check(bool(child) and "Deniz" in cv, "farklı kökenli iframe içi dolduruldu")
                check(await submits(page) == 0, "submit olayı yok")
                check(len(navs) == nav0, "gezinme yok")
                await shot(page, f"10_{name.replace('.html', '')}_sayfa")
                await shot(panel, f"11_{name.replace('.html', '')}_panel")
                await panel.close()
                await page.close()
            check(not parent_posts and not child_posts, f"fixture sunucularına POST yok ({parent_posts + child_posts})")

            # --- sonradan eklenen çerçeve: webNavigation ile yeniden enjeksiyon ---------------------------
            print("[sonradan yüklenen iframe]")
            page = await ctx.new_page()
            await page.goto(f"http://127.0.0.1:{PARENT_PORT}/tr_kodrob.html", wait_until="load")
            panel = await panel_page(ctx, ext_id, None)
            tid = await tab_id(panel, f"http://127.0.0.1:{PARENT_PORT}/tr_kodrob.html")
            await panel.goto(f"chrome-extension://{ext_id}/sidepanel.html?tab={tid}")
            await panel.click("button:has-text('Doldur')")
            await page.wait_for_timeout(2000)
            await page.evaluate(f"""() => {{ const f = document.createElement('iframe'); f.width = 900; f.height = 1200;
                f.src = 'http://localhost:{CHILD_PORT}/lever_spotify.html'; document.body.appendChild(f); }}""")
            await page.wait_for_timeout(4000)
            late = [f for f in page.frames if "lever_spotify" in f.url]
            lv = await late[0].evaluate("() => [...document.querySelectorAll('input')].map(e=>e.value).filter(Boolean)") if late else []
            check(any("deniz.yilmaz@example.com" == v for v in lv), "sonradan eklenen farklı kökenli iframe dolduruldu")
            check(await submits(page) == 0, "submit olayı yok")
            await panel.close()
            await page.close()

            # --- Aç ve doldur + fill-context ---------------------------------------------------------------
            print("[aç ve doldur]")
            panel = await panel_page(ctx, ext_id, None)
            await panel.click("role=tab[name='Akış']")
            await panel.click(".item")
            await panel.wait_for_selector("text=Aç ve doldur")
            await panel.click("text=Aç ve doldur")
            await asyncio.sleep(3)
            job_page = [p for p in ctx.pages if "lever_spotify" in p.url][-1]
            tid = await tab_id(panel, f"http://127.0.0.1:{PARENT_PORT}/lever_spotify.html")
            await panel.goto(f"chrome-extension://{ext_id}/sidepanel.html?tab={tid}")
            await panel.wait_for_function("() => Number(document.querySelector('[data-testid=filled-count]')?.textContent || 0) > 0", timeout=15000)
            text = await panel.inner_text("body")
            check("Backend Engineer" in text, "panel ilanla eşleşti (fill-context)")
            check("İlan olarak kaydet" not in text, "eşleşen sekmede kaydet düğmesi yok")
            check(await submits(job_page) == 0, "submit olayı yok")
            await shot(panel, "20_ac_ve_doldur_panel")
            await shot(job_page, "21_ac_ve_doldur_sayfa")
            st, ctxr = http_json("GET", f"/api/jobs/{job_id}/fill-context", None, token)
            check(st == 200, f"fill-context {st}")

            # --- eşleşmeyen sekme: İlan olarak kaydet -------------------------------------------------------
            print("[ilan olarak kaydet]")
            page = await ctx.new_page()
            await page.goto(f"http://127.0.0.1:{PARENT_PORT}/workable_skroutz.html", wait_until="load")
            tid = await tab_id(panel, f"http://127.0.0.1:{PARENT_PORT}/workable_skroutz.html")
            await panel.goto(f"chrome-extension://{ext_id}/sidepanel.html?tab={tid}")
            await panel.wait_for_selector("text=İlan olarak kaydet", timeout=10000)
            await panel.click("text=İlan olarak kaydet")
            await panel.wait_for_selector(".note.ok, .note.err", timeout=20000)
            note = await panel.inner_text(".note.ok, .note.err")
            # Sunucu yerel adresleri çekmez; sözleşmeye uygun hata ya da kayıt ikisi de kabul.
            print(f"  bilgi: save-url yanıtı: {note}")
            check(bool(note), "save-url sonucu panelde")
            await shot(panel, "30_ilan_olarak_kaydet")
            await page.close()

            # --- kayıtlı cevaplar ------------------------------------------------------------------------
            print("[cevaplar]")
            await panel.goto(f"chrome-extension://{ext_id}/sidepanel.html")
            await panel.click("role=tab[name='Cevaplar']")
            await panel.wait_for_selector("text=Çalışma şekli", timeout=10000)
            await panel.fill("input[placeholder=Soru]", "Ne zaman başlayabilirsin?")
            await panel.fill("textarea[placeholder=Cevap]", "İki hafta içinde")
            await panel.click("button:has-text('Ekle')")
            await panel.wait_for_selector("text=Ne zaman başlayabilirsin?", timeout=10000)
            check(True, "kayıtlı cevap eklendi ve listelendi")
            await shot(panel, "40_cevaplar")

            # --- gerçek Greenhouse formu (gönderilmez) -----------------------------------------------------
            if greenhouse:
                print(f"[greenhouse gerçek: {greenhouse}]")
                page = await ctx.new_page()
                blocked: list[str] = []

                async def guard(route):
                    if route.request.method not in ("GET", "HEAD", "OPTIONS"):
                        blocked.append(f"{route.request.method} {route.request.url[:80]}")
                        await route.abort()
                    else:
                        await route.continue_()
                await page.route("**/*", guard)
                await page.goto(greenhouse, wait_until="load", timeout=60000)
                await page.wait_for_timeout(3000)
                engine_on = False
                for f in page.frames:
                    try:
                        engine_on = engine_on or await f.evaluate("() => !!document.querySelector('form')")
                    except Exception:
                        pass
                tid = await tab_id(panel, greenhouse[:40])
                await panel.goto(f"chrome-extension://{ext_id}/sidepanel.html?tab={tid}")
                await panel.wait_for_timeout(1500)
                pre = await panel.inner_text("body")
                check("Bu sayfada form var" in pre, "bilinen alan adında motor kendiliğinden kuruldu ve formu gördü")
                await panel.click("button:has-text('Doldur')")
                try:
                    await panel.wait_for_function("() => Number(document.querySelector('[data-testid=filled-count]')?.textContent || 0) > 0", timeout=20000)
                except Exception:
                    pass
                await page.wait_for_timeout(2500)
                vals = await form_values(page)
                check("Deniz" in vals and "deniz.yilmaz@example.com" in vals, "gerçek Greenhouse formunda ad ve e-posta dolu")
                check(await submits(page) == 0, "submit olayı yok")
                check(not [b for b in blocked if "greenhouse" in b and "applications" in b], f"başvuru POST'u yok ({blocked[:3]})")
                await shot(page, "50_greenhouse_sayfa")
                await shot(panel, "51_greenhouse_panel")
                await page.close()

            await ctx.close()
    finally:
        be.terminate()
        be.wait(timeout=10)
    print()
    print("SONUÇ:", "BAŞARILI" if not failures else f"{len(failures)} HATA")
    for f in failures:
        print("  -", f)
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--greenhouse", default=None)
    asyncio.run(main(ap.parse_args().greenhouse))
