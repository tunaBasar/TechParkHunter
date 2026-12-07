"""Arayüzü GERÇEK backend'e karşı gezen duman testi (mock değil).

Çalıştırma (repo kökünden):
    cd backend && uv run python ../frontend/scripts/ui_smoke_real.py

Ne yapar:
- backend/data ve backend/techpark_hunter.db'yi scratch dizine KOPYALAR (gerçek
  dosyalara yazmaz; browser_profile kopyalanmaz), giriş tablolarını kopyada sıfırlar.
- Backend'i AUTH_REQUIRED=true ile scratch DATA_DIR/DATABASE_URL üzerinde başlatır,
  ilk kurulumu API ile yapar (setup_code scratch DATA_DIR'den), zamanlanmış toplamayı kapatır.
- Frontend'i VITE_API_BASE ile derleyip `vite preview` ile sunar.
- Playwright ile token'ı localStorage'a koyar, App.jsx'teki tüm rotaları ve /kurulum
  sihirbazının 4 adımını tıklayarak gezer; pageerror, console.error, boş #root ve
  ErrorBoundary kartını hata sayar. Tüm GET uçlarının yanıt biçimini scratch/get_shapes.json'a yazar.
Çıkış kodu: hata yoksa 0.
"""
from __future__ import annotations

import json
import os
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
SCRATCH = Path(os.environ.get("UI_SMOKE_DIR", Path.home() / ".jcode/scratch/ui_real"))
PASSWORD = "smoke-test-password-123"

ROUTES = ["/", "/basvurularim", "/onay", "/ben", "/basvuran", "/menu", "/profil",
          "/saglayicilar", "/kaynaklar", "/ayarlar", "/firmalar", "/claude"]
GETS = ["/auth/status", "/settings", "/applications", "/push/vapid-key", "/profile/prompt",
        "/knowledge/docs", "/knowledge/enrich", "/knowledge/suggestions", "/ai/providers",
        "/ai/routing", "/jobs/", "/jobs/sources", "/alerts", "/companies/", "/applicant",
        "/live/sessions", "/mcp/info", "/mcp/clients", "/queue", "/queue/progress",
        "/outreach/inbox"]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def http(method: str, url: str, body=None, token: str | None = None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")[:300]


def wait_http(url: str, timeout: float = 60) -> None:
    end = time.time() + timeout
    while time.time() < end:
        try:
            urllib.request.urlopen(url, timeout=2)
            return
        except urllib.error.HTTPError:
            return
        except Exception:
            time.sleep(0.4)
    raise RuntimeError(f"{url} açılmadı")


def shape(v, depth=0):
    if isinstance(v, dict):
        if depth > 1:
            return "{...}"
        return {k: shape(x, depth + 1) for k, x in list(v.items())[:25]}
    if isinstance(v, list):
        return [shape(v[0], depth + 1)] if v else []
    return type(v).__name__


def prepare_scratch() -> tuple[Path, Path]:
    if SCRATCH.exists():
        shutil.rmtree(SCRATCH)
    data = SCRATCH / "data"
    shutil.copytree(BACKEND / "data", data, ignore=shutil.ignore_patterns("browser_profile*"))
    db = SCRATCH / "techpark_hunter.db"
    shutil.copy2(BACKEND / "techpark_hunter.db", db)
    for p in [db, *data.glob("*.db")]:
        with sqlite3.connect(p) as c:
            for t in ("auth_user", "auth_tokens"):
                try:
                    c.execute(f"DELETE FROM {t}")
                except sqlite3.OperationalError:
                    pass
    (data / "setup_code.txt").unlink(missing_ok=True)
    return data, db


NOW = "2026-01-01T00:00:00+00:00"
SEED = {
    "jobs": [dict(id="smokejob1", source="linkedin", external_id="1", url="https://example.com/j/1",
                  title="Junior Backend Developer (çok uzun başlık deneme metni taşma kontrolü için yazıldı)",
                  company="Örnek Yazılım A.Ş.", location="Ankara", remote=0, description="Python, FastAPI " * 40,
                  apply_url="https://example.com/apply/1", apply_type="external", collected_at=NOW, tags="[]",
                  salary="", status="new", ats_score=70,
                  ats='{"score": 70, "matched_labels": ["Python"], "missing_entirely_labels": ["Go"]}',
                  ai_eval='{"score": 72, "decision": "apply", "reasons": ["Uyumlu"], "reason": "Uyumlu", "risks": []}',
                  updated_at=NOW)],
    "applications": [dict(company="Örnek Yazılım A.Ş.", position="Junior Backend Geliştirici", channel="linkedin",
                          location="Ankara", applied_at="2026-01-01", status="gönderildi", notes="", source_ref="smoke:1"),
                     dict(company="ÇokUzunFirmaAdıBoşluksuzTaşmaDenemesiAnonimŞirketiTeknolojiVeYazılımHizmetleri",
                          position="Veri Analisti", channel="e-posta", location="", applied_at="2026-01-02",
                          status="interview", notes="", source_ref="smoke:2")],
    "alerts": [dict(site="linkedin", query="junior backend", location="Ankara", status="proposed", created_at=NOW, updated_at=NOW),
               dict(site="indeed", query="python", location="", status="active", created_at=NOW, updated_at=NOW)],
    "outreach_queue": [dict(type="email", status="draft", job_title="Junior Backend", company="Örnek Yazılım A.Ş.",
                            to_addr="ik@example.com", subject="Başvuru", body="Merhaba", warnings="[]", created_at=NOW),
                       dict(type="linkedin_invite", status="draft", company="Deneme", contact_name="Ayşe",
                            profile_url="https://www.linkedin.com/in/ornek/", body="Merhaba", warnings="[]", created_at=NOW)],
    "knowledge_suggestions": [dict(source_url="https://example.com", text="Yeni proje", evidence="kanıt", created_at=NOW)],
    "ai_providers": [dict(id="smokeprov", type="openai", mode="api_key", label="Smoke sağlayıcı", model="gpt-x",
                          created_at=NOW, updated_at=NOW)],
}


def seed(db: Path) -> None:
    """Liste ekranlarının gerçek satırlarla çizilmesi için scratch DB'ye örnek kayıt ekler."""
    with sqlite3.connect(db) as c:
        for table, rows in SEED.items():
            cols = {r[1] for r in c.execute(f"PRAGMA table_info({table})")}
            for row in rows:
                row = {k: v for k, v in row.items() if k in cols}
                c.execute(f"INSERT OR IGNORE INTO {table} ({','.join(row)}) VALUES ({','.join('?' * len(row))})",
                          list(row.values()))


def kind(v):
    return "list" if isinstance(v, list) else "dict" if isinstance(v, dict) else "scalar"


WARNINGS: list[str] = []


def compare(path: str, mock, real, errors: list[str], where="") -> None:
    """Mock yanıtı gerçek yanıtla aynı biçimde mi? Tür farkı ve mock'un uydurduğu (gerçekte
    olmayan) alanlar hatadır; mock'ta eksik gerçek alanlar yalnızca uyarıdır."""
    if real is None or mock is None:
        return
    if kind(mock) != kind(real):
        errors.append(f"mock≠gerçek {path}{where}: mock {kind(mock)}, gerçek {kind(real)}")
        return
    if isinstance(real, dict):
        missing = [k for k in real if k not in mock]
        extra = [k for k in mock if k not in real]
        if not where.endswith(".values"):
            if missing:
                WARNINGS.append(f"mock {path}{where}: eksik alanlar {missing}")
            if extra and real:
                errors.append(f"mock≠gerçek {path}{where}: gerçekte olmayan alanlar {extra}")
        for k in real:
            if k in mock and where.count(".") < 2:
                compare(path, mock[k], real[k], errors, f"{where}.{k}")
    elif isinstance(real, list) and real and mock:
        compare(path, mock[0], real[0], errors, f"{where}[0]")


def mock_responses() -> dict:
    js = ("import {mockRequest} from './src/lib/mock.js'; const o={}; for (const p of %s) {"
          " try { o[p] = await mockRequest('GET', p); } catch (e) { o[p] = null; } } console.log(JSON.stringify(o));"
          % json.dumps(GETS))
    out = subprocess.run(["node", "--input-type=module", "-e", js], cwd=FRONTEND, capture_output=True, text=True)
    return json.loads(out.stdout.strip().splitlines()[-1]) if out.returncode == 0 else {}


def new_page(br, vp, token, errors, current):
    ctx = br.new_context(viewport=vp, service_workers="block")
    ctx.add_init_script(f"localStorage.setItem('tph_token', {json.dumps(token)});")
    page = ctx.new_page()
    page.on("pageerror", lambda e: errors.append(f"{current['route']}: pageerror: {e}"))
    # Beklenen 404'ler (paketi olmayan ilan, olmayan canlı oturum) tarayıcıda "Failed to load
    # resource" olarak düşer; bunları yanıt durumundan ayrıca değerlendiriyoruz (5xx hata).
    page.on("console", lambda m: m.type == "error" and not m.text.startswith("Failed to load resource")
            and errors.append(f"{current['route']}: console.error: {m.text[:300]}"))
    page.on("response", lambda r: r.status >= 500 and errors.append(
        f"{current['route']}: {r.status} {r.url}"))
    return page


def check(page, route, errors, shots=None, name=""):
    page.wait_for_timeout(1000)
    if page.evaluate("document.querySelector('#root')?.children.length || 0") == 0:
        errors.append(f"{route}: #root boş")
    if page.locator("text=Bu ekran açılamadı").count():
        errors.append(f"{route}: ErrorBoundary kartı göründü")
    sw, iw = page.evaluate("[document.scrollingElement.scrollWidth, window.innerWidth]")
    if sw > iw:
        errors.append(f"{route}: yatay taşma ({sw}px > {iw}px)")
    if shots is not None:
        page.screenshot(path=str(shots / f"{name}.png"), full_page=True)


def crawl(br, vp_name, vp, web, api, token, errors, shots):
    current = {"route": ""}
    page = new_page(br, vp, token, errors, current)
    routes = [*ROUTES, "/ilan/smokejob1", "/canli/yok"]
    for r in routes:
        current["route"] = f"[{vp_name}] {r}"
        page.goto(web + r, wait_until="networkidle")
        check(page, current["route"], errors, shots, f"{vp_name}_{r.strip('/').replace('/', '_') or 'akis'}")
        print(f"{current['route']}  ({len(errors)} hata toplam)")
    page.context.close()


def wizard(br, web, token, errors):
    current = {"route": "/kurulum adım 1"}
    page = new_page(br, {"width": 390, "height": 844}, token, errors, current)
    page.goto(web + "/kurulum", wait_until="networkidle")
    check(page, current["route"], errors)
    for i in range(3):
        skip = page.get_by_role("button", name="Şimdilik atla")
        btn = page.get_by_role("button", name="Devam", exact=True)
        if skip.count():
            skip.first.click()
        elif btn.count() and btn.first.is_enabled():
            btn.first.click()
        else:
            errors.append(f"/kurulum adım {i + 1}: ilerlenemedi")
            break
        current["route"] = f"/kurulum adım {i + 2}"
        check(page, current["route"], errors)
    if page.locator("h1", has_text="Kaynakları aç").count():
        n = page.locator(".list-item").count()
        print(f"sihirbaz adım 4: {n} kaynak listelendi")
        if n == 0:
            errors.append("/kurulum adım 4: kaynak listesi boş")
        else:
            page.locator(".list-item").first.locator("[role=switch], input[type=checkbox], button").last.click()
            current["route"] = "/kurulum adım 4 (aç/kapa)"
            check(page, current["route"], errors)
    else:
        errors.append("/kurulum: 4. adıma ulaşılamadı")
    page.context.close()


def main() -> int:
    data, db = prepare_scratch()
    api_port, web_port = free_port(), free_port()
    api = f"http://127.0.0.1:{api_port}"
    web = f"http://127.0.0.1:{web_port}"
    env = {**os.environ, "DATA_DIR": str(data), "DATABASE_URL": str(db), "AUTH_REQUIRED": "true",
           "ALLOWED_ORIGINS": web, "BROWSER_PROFILE_DIR": str(SCRATCH / "browser_profile"),
           "CV_INVENTORY_PATH": str(data / "profile/cv_inventory.yaml"), "TPH_SETUP_CODE": "",
           "ALERTS_LIVE_SETUP": "false"}
    log = open(SCRATCH / "backend.log", "w")
    procs = [subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(api_port)],
                              cwd=BACKEND, env=env, stdout=log, stderr=subprocess.STDOUT,
                              start_new_session=True)]
    errors: list[str] = []
    try:
        wait_http(f"{api}/api/auth/status")
        http("GET", f"{api}/api/auth/status")
        code = (data / "setup_code.txt").read_text().strip()
        st, res = http("POST", f"{api}/api/auth/setup", {"password": PASSWORD, "setup_code": code})
        assert st == 200, (st, res)
        token = res["token"]
        http("PUT", f"{api}/api/settings", {"collect_times": []}, token)
        seed(db)

        shapes = {}
        mocks = mock_responses()
        for g in GETS:
            st, res = http("GET", f"{api}/api{g}", token=token)
            shapes[g] = {"status": st, "shape": shape(res) if st == 200 else res}
            if st == 200:
                compare(g, mocks.get(g), res, errors)
            else:
                errors.append(f"GET {g}: {st}")
        (SCRATCH / "get_shapes.json").write_text(json.dumps(shapes, ensure_ascii=False, indent=1))

        subprocess.run(["npm", "run", "build"], cwd=FRONTEND, check=True, stdout=subprocess.DEVNULL,
                       env={**os.environ, "VITE_API_BASE": api, "VITE_USE_MOCKS": "0"})
        procs.append(subprocess.Popen(["npx", "vite", "preview", "--host", "127.0.0.1", "--port", str(web_port),
                                       "--strictPort"], cwd=FRONTEND, stdout=subprocess.DEVNULL,
                                      stderr=subprocess.DEVNULL, start_new_session=True))
        wait_http(web)

        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            br = pw.chromium.launch()
            shots = SCRATCH / "shots"
            shots.mkdir(exist_ok=True)
            for vp_name, vp in (("masaustu", {"width": 1920, "height": 1080}), ("mobil", {"width": 390, "height": 844})):
                crawl(br, vp_name, vp, web, api, token, errors, shots)
            wizard(br, web, token, errors)
            br.close()
    finally:
        for p in procs:
            try:
                os.killpg(p.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        log.close()

    print("\n== SONUÇ ==")
    for w in WARNINGS:
        print("uyarı", w)
    for e in errors:
        print("HATA", e)
    print(f"{len(errors)} hata. GET biçimleri: {SCRATCH / 'get_shapes.json'}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
