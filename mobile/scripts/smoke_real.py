"""Expo uygulamasını (react-native-web hedefi) GERÇEK backend'e karşı gezen duman testi.

Çalıştırma (repo kökünden):
    cd backend && uv run python ../mobile/scripts/smoke_real.py

Ne yapar (eski Vite arayüzünün duman testi yaklaşımı):
- backend/data ve backend/techpark_hunter.db'yi scratch dizine KOPYALAR
  (~/.jcode/scratch/mobile_real/; browser_profile kopyalanmaz), giriş tablolarını kopyada sıfırlar,
  kopyayı `scripts.migrate_to_multiuser --apply` ile çok kullanıcılı yerleşime taşır (1 numaralı
  yönetici = smoke hesabı).
- Backend'i AUTH_REQUIRED=true ile scratch DATA_DIR/DATABASE_URL üzerinde başlatır, zamanlanmış
  toplamayı kapatır, örnek ilan/paket/kuyruk/alarmı 1 numaralı kullanıcının DB'sine
  (data/users/1/tph.db) ekler.
- Uygulamayı `expo export --platform web` ile derler, statik sunar (SPA yedeği index.html).
- Playwright 390x844: giriş ekranından e-posta+şifreyle girer, /hesap ve /arkadaslar'ı gezer
  (davet oluşturur, listede görür), ikinci hesabı davet koduyla kayıt ekranından açar ve onun
  Akış/Başvurular ekranlarının boş geldiğini (yalıtım), /arkadaslar'ın "yetkin yok" dediğini denetler; tüm rotaları ve /kurulum sihirbazının
  4 adımını gezer, birkaç etkileşim yapar (filtre, sekme, seçim, açılır liste; gönderim/doldurma YOK).
  pageerror, console.error (Zod "[zod]" dahil), ErrorBoundary kartı, 5xx yanıt = hata.
- Ekran görüntüleri: scratch/shots/. Çıkış kodu: hata yoksa 0.
"""
from __future__ import annotations

import functools
import http.server as httpserver
import json
import os
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
MOBILE = ROOT / "mobile"
SCRATCH = Path(os.environ.get("MOBILE_SMOKE_DIR", Path.home() / ".jcode/scratch/mobile_real"))
SHOTS = SCRATCH / "shots"
PASSWORD = "smoke-test-password-123"
EMAIL = "smoke@ornek.test"
NAME = "Smoke Test"

ROUTES = ["/", "/basvurular", "/onay", "/ben", "/basvuran", "/hayat-belgesi", "/profil", "/saglayicilar",
          "/kayitli-cevaplar", "/tarayici", "/platformlar", "/claude", "/ayarlar", "/ilan/smokejob1", "/ilan/smokejob2",
          "/bildirimler", "/hesap", "/arkadaslar", "/kampanya"]
EMAIL2 = "arkadas@ornek.test"
PASSWORD2 = "arkadas-parola-456"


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


def wait_http(url: str, timeout: float = 90) -> None:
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
    SHOTS.mkdir(parents=True, exist_ok=True)
    # Çok kullanıcılı yerleşime taşı (yalnız scratch kopyası). CV_PATH kopya dışına işaret etmesin.
    env = {**os.environ, "DATA_DIR": str(data), "DATABASE_URL": str(db), "CV_PATH": str(SCRATCH / "yok.pdf"),
           "CV_INVENTORY_PATH": str(data / "profile/cv_inventory.yaml")}
    r = subprocess.run([sys.executable, "-m", "scripts.migrate_to_multiuser", "--email", EMAIL, "--name", NAME,
                        "--password", PASSWORD, "--apply"], cwd=BACKEND, env=env, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"taşıma başarısız:\n{r.stdout}\n{r.stderr[-2000:]}")
    return data, db


NOW = "2026-01-01T00:00:00+00:00"


def seed_rows(cv_pdf: Path) -> dict:
    long_title = "Junior Backend Developer (çok uzun başlık deneme metni taşma kontrolü için yazıldı)"
    return {
        "jobs": [
            dict(id="smokejob1", source="linkedin", external_id="1", url="https://example.com/j/1", title=long_title,
                 company="Örnek Yazılım A.Ş.", location="Ankara", remote=0, description="Python, FastAPI " * 40,
                 apply_url="https://example.com/apply/1", apply_type="external", collected_at=NOW, tags="[]",
                 salary="", status="packet_ready", ats_score=70,
                 ats=json.dumps({"lang": "tr", "tailored": {"score": 70, "signals": ["5+ yıl deneyim"], "flags": [],
                                                           "matched_labels": ["Python", "FastAPI"],
                                                           "missing_entirely_labels": ["Go"]}}),
                 ai_eval=json.dumps({"score": 72, "score_version": 2, "base": 50, "decision": "apply",
                                     "breakdown": [{"points": 12, "kind": "skill", "text": "Python ve FastAPI projelerde var"},
                                                   {"points": 8, "kind": "project", "text": "REST API projesi ilana yakın"},
                                                   {"points": 6, "kind": "education", "text": "Bilgisayar mühendisliği"},
                                                   {"points": 4, "kind": "language", "text": "İngilizce B2"},
                                                   {"points": -8, "kind": "experience", "text": "İlan 3 yıl deneyim istiyor"},
                                                   {"points": -4, "kind": "skill", "text": "Go deneyimi yok"}],
                                     "notes": ["Ankara, ofisten çalışma", "Maaş belirtilmemiş"],
                                     "reasons": ["Python uyumlu"], "reason": "Uyumlu bir junior ilanı",
                                     "risks": ["Kıdem beklentisi"], "evaluated_at": NOW}),
                 updated_at=NOW),
            dict(id="smokejob2", source="kariyernet", external_id="2", url="https://example.com/j/2",
                 title="Veri Analisti", company="Deneme Teknoloji", location="İstanbul", remote=1,
                 description="SQL, Python", apply_url="", apply_type="external", collected_at=NOW, tags="[]",
                 salary="", status="new", ats_score=35, ats="{}", ai_eval="{}", updated_at=NOW),
            dict(id="smokejob3", source="linkedin", external_id="3", url="https://example.com/j/3",
                 title="Frontend Geliştirici", company="Eski Puan Ltd.", location="İzmir", remote=1,
                 description="React, TypeScript", apply_url="", apply_type="external", collected_at=NOW, tags="[]",
                 salary="", status="new", ats_score=50, ats="{}",
                 ai_eval=json.dumps({"score": 64, "decision": "maybe", "reason": "React deneyimi var",
                                     "reasons": ["React"], "risks": [], "evaluated_at": NOW}), updated_at=NOW),
        ],
        "packets": [dict(id="smokepkt1", job_id="smokejob1", status="ready", lang="tr", cv_path=str(cv_pdf),
                         cv_json="{}", cv_info="{}", cover_letter="Sayın Yetkili,\nBaşvurumu sunarım.",
                         answers=json.dumps([{"key": "why", "question": "Neden biz?", "answer": "Çünkü…", "source": "life_doc"},
                                             {"key": "salary", "question": "Maaş beklentisi", "answer": "Görüşülür", "source": "profile"}]),
                         removed=json.dumps([{"section": "experience", "text": "Uydurma cümle", "reasons": ["Belgede yok"]}]),
                         rewrites=json.dumps([{"kind": "rewrite", "section": "cover", "from": "Eski", "to": "Yeni", "reasons": ["Abartı"]}]),
                         warnings=json.dumps(["CV tek sayfaya sığmadı."]), edit_warnings="[]",
                         company="Örnek Yazılım A.Ş.", title=long_title, apply_url="https://example.com/apply/1",
                         error="", company_duplicate=json.dumps(["Örnek Yazılım A.Ş."]), user_edited=0,
                         created_at=NOW, updated_at=NOW)],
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


def seed(db: Path, data: Path) -> None:
    """`db` ve `data` kullanıcının (users/1) veritabanı ve dizinidir."""
    cv = data / "applications" / "packets" / "smokepkt1.pdf"
    cv.parent.mkdir(parents=True, exist_ok=True)
    cv.write_bytes(b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n")
    with sqlite3.connect(db) as c:
        for table, rows in seed_rows(cv).items():
            cols = {r[1] for r in c.execute(f"PRAGMA table_info({table})")}
            if not cols:
                print(f"uyarı: {table} tablosu yok, tohum atlandı")
                continue
            for row in rows:
                row = {k: v for k, v in row.items() if k in cols}
                c.execute(f"INSERT OR IGNORE INTO {table} ({','.join(row)}) VALUES ({','.join('?' * len(row))})",
                          list(row.values()))


class SpaHandler(httpserver.SimpleHTTPRequestHandler):
    """Statik dosya; bulunamayan yol -> index.html (Expo Router istemci tarafında çözer)."""

    def log_message(self, *a):
        pass

    def send_head(self):
        path = Path(self.translate_path(self.path))
        if not path.exists() or (path.is_dir() and not (path / "index.html").exists()):
            self.path = "/index.html"
        return super().send_head()


def serve(dist: Path, port: int):
    srv = httpserver.ThreadingHTTPServer(("127.0.0.1", port), functools.partial(SpaHandler, directory=str(dist)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def new_page(br, errors, current, storage: dict):
    ctx = br.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True,
                         has_touch=True, locale="tr-TR", service_workers="block")
    storage = {"tph_intro_seen": "1", **storage}
    js = "".join(f"localStorage.setItem({json.dumps(k)}, {json.dumps(v)});" for k, v in storage.items())
    ctx.add_init_script(js)
    page = ctx.new_page()
    page.on("pageerror", lambda e: errors.append(f"{current['route']}: pageerror: {e}"))
    # Beklenen 404'ler (paketi olmayan ilan, olmayan canlı oturum) "Failed to load resource" olarak
    # düşer; durumları ayrıca değerlendirilir (5xx = hata).
    page.on("console", lambda m: m.type == "error" and not m.text.startswith("Failed to load resource")
            and errors.append(f"{current['route']}: console.error: {m.text[:300]}"))
    page.on("response", lambda r: r.status >= 500 and errors.append(f"{current['route']}: {r.status} {r.url}"))
    return page


def check(page, route, errors, name=None):
    page.wait_for_timeout(1200)
    if page.locator("text=Bu ekran açılamadı").count():
        errors.append(f"{route}: ErrorBoundary kartı göründü")
    if page.locator("text=Sunucu yanıtı beklenen biçimde değil").count():
        errors.append(f"{route}: Zod doğrulama hatası ekranda")
    if page.evaluate("document.body.innerText.trim().length") < 5:
        errors.append(f"{route}: boş ekran")
    if name:
        page.screenshot(path=str(SHOTS / f"{name}.png"))


def shot_name(r: str) -> str:
    return r.strip("/").replace("/", "_") or "akis"


def login_flow(br, web, api, errors):
    current = {"route": "/giris"}
    page = new_page(br, errors, current, {"tph_server": api})
    page.goto(web + "/", wait_until="networkidle")
    page.get_by_role("button", name="Giriş yap").wait_for(timeout=20000)
    check(page, "/giris", errors, "giris")
    page.get_by_label("E-posta", exact=True).fill(EMAIL)
    page.get_by_label("Şifre", exact=True).fill(PASSWORD)
    page.get_by_role("button", name="Giriş yap").click()
    page.get_by_text("Önerilen", exact=True).first.wait_for(timeout=20000)
    token = page.evaluate("localStorage.getItem('tph_token')")
    if not token:
        errors.append("/giris: girişten sonra token saklanmadı")
    check(page, "/giris -> akış", errors)
    page.context.close()
    return token


def friends_flow(br, web, api, token, errors) -> str | None:
    """Yönetici: /hesap ve /arkadaslar, davet oluştur; dönen davet kodu."""
    current = {"route": "/hesap"}
    page = new_page(br, errors, current, {"tph_server": api, "tph_token": token})
    page.goto(web + "/hesap", wait_until="networkidle")
    check(page, "/hesap", errors, "hesap_admin")
    for t in (EMAIL, "Şifre değiştir", "Yönetici hesabı uygulamadan silinemez"):
        if not page.get_by_text(t).count():
            errors.append(f"/hesap: '{t}' görünmedi")
    current["route"] = "/arkadaslar"
    page.goto(web + "/arkadaslar", wait_until="networkidle")
    check(page, "/arkadaslar", errors)
    page.get_by_label("Not", exact=True).fill("Smoke arkadaş")
    page.get_by_role("button", name="Davet oluştur").click()
    page.get_by_text("Davet kodu, 7 gün geçerli").wait_for(timeout=10000)
    page.wait_for_timeout(800)
    st, invites = http("GET", f"{api}/api/admin/invites", token=token)
    code = invites[0]["code"] if st == 200 and invites else None
    if not code:
        errors.append("/arkadaslar: davet oluşmadı")
    elif not page.get_by_text(code).count():
        errors.append("/arkadaslar: yeni davet kodu ekranda yok")
    if not page.get_by_text("Smoke arkadaş").count():
        errors.append("/arkadaslar: davet listede notuyla görünmedi")
    check(page, "/arkadaslar davet", errors, "arkadaslar_davet")
    page.context.close()
    return code


def second_user_flow(br, web, api, code, errors) -> None:
    """Davet koduyla kayıt; ikinci hesabın verisi boş (yalıtım), /arkadaslar kapalı."""
    current = {"route": "/giris kayıt"}
    page = new_page(br, errors, current, {"tph_server": api})
    page.goto(web + "/", wait_until="networkidle")
    page.get_by_role("button", name="Giriş yap").wait_for(timeout=20000)
    page.get_by_role("button", name="Davet kodum var").click()
    page.get_by_label("Davet kodu", exact=True).fill(code)
    page.get_by_label("Ad", exact=True).fill("Arkadaş Smoke")
    page.get_by_label("E-posta", exact=True).fill(EMAIL2)
    page.get_by_label("Şifre", exact=True).fill(PASSWORD2)
    page.get_by_label("Şifre tekrar", exact=True).fill(PASSWORD2)
    check(page, current["route"], errors, "kayit")
    page.get_by_role("button", name="Kayıt ol").click()
    page.wait_for_function("!!localStorage.getItem('tph_token')", timeout=20000)
    page.wait_for_timeout(1500)
    check(page, "/giris kayıt -> sonrası", errors, "kayit_sonrasi")
    token2 = page.evaluate("localStorage.getItem('tph_token')")
    st, me = http("GET", f"{api}/api/auth/me", token=token2)
    if st != 200 or me.get("email") != EMAIL2 or me.get("is_admin"):
        errors.append(f"kayıt: /auth/me beklenmedik: {st} {me}")
    for r, name in (("/", "akis_2"), ("/basvurular", "basvurular_2")):
        current["route"] = f"{r} (2. hesap)"
        page.goto(web + r, wait_until="networkidle")
        check(page, current["route"], errors, name)
        for leak in ("Örnek Yazılım A.Ş.", "Junior Backend", "ÇokUzunFirmaAdı"):
            if page.get_by_text(leak).count():
                errors.append(f"{current['route']}: yalıtım ihlali, '{leak}' görünüyor")
    if not page.get_by_text("Başvuru yok", exact=True).count():
        errors.append("/basvurular (2. hesap): boş durum görünmedi")
    current["route"] = "/ (2. hesap) boş"
    page.goto(web + "/", wait_until="networkidle")
    page.get_by_role("button", name="Tümü", exact=True).first.click()
    page.wait_for_timeout(800)
    if not page.get_by_text("Bu filtrede ilan yok").count():
        errors.append("/ (2. hesap): akış boş değil")
    current["route"] = "/arkadaslar (2. hesap)"
    page.goto(web + "/arkadaslar", wait_until="networkidle")
    check(page, current["route"], errors, "arkadaslar_2")
    if not page.get_by_text("Yalnız yönetici", exact=True).count():
        errors.append("/arkadaslar (2. hesap): 'yetkin yok' görünmedi")
    current["route"] = "/hesap (2. hesap)"
    page.goto(web + "/hesap", wait_until="networkidle")
    check(page, current["route"], errors, "hesap_2")
    if not page.get_by_role("button", name="Hesabımı sil").count():
        errors.append("/hesap (2. hesap): 'Hesabımı sil' yok")
    page.context.close()


def crawl(br, web, api, token, errors):
    current = {"route": ""}
    page = new_page(br, errors, current, {"tph_server": api, "tph_token": token})
    for r in ROUTES:
        current["route"] = r
        page.goto(web + r, wait_until="networkidle")
        check(page, r, errors, shot_name(r))
        print(f"{r}  ({len(errors)} hata toplam)")

    # Etkileşimler (gönderim, form doldurma, giriş YOK).
    current["route"] = "/ etkileşim"
    page.goto(web + "/", wait_until="networkidle")
    for f in ("Puanlanmamış", "Tümü", "Önerilen"):
        page.get_by_role("button", name=f, exact=True).first.click()
        page.wait_for_timeout(250)
    if not page.get_by_text("Örnek Yazılım A.Ş.").count():
        errors.append("/: tohum ilan akışta görünmedi")
    page.get_by_role("button", name="İlan ekle").first.click()
    check(page, "/ ilan ekle sayfası", errors, "akis_ilan_ekle")
    page.get_by_role("button", name="Kapat").last.click()

    current["route"] = "/ilan/smokejob1 etkileşim"
    page.goto(web + "/ilan/smokejob1", wait_until="networkidle")
    page.get_by_text("CV ve ön yazı", exact=True).wait_for(timeout=15000)
    for t in ("Çıkarılan 1 cümle", "Yeniden yazılan 1 cümle"):
        b = page.get_by_role("button", name=t)
        if b.count():
            b.first.click()
        else:
            errors.append(f"/ilan/smokejob1: '{t}' yok")
    for t in ("Uydurma cümle", "Python", "5+ yıl deneyim", "Neden biz?", "Uyum", "Notlar", "İlan 3 yıl deneyim istiyor"):
        if not page.get_by_text(t).count():
            errors.append(f"/ilan/smokejob1: '{t}' görünmedi")
    page.get_by_label("Ön yazı").fill("Sayın Yetkili,\nDüzenlenmiş metin.")
    page.get_by_role("button", name="Düzenlemeleri kaydet").click()
    page.wait_for_timeout(1500)
    check(page, "/ilan/smokejob1 kaydet", errors, "ilan_paket")

    for t in ("Hazır", "Başvur", "Uygun"):
        if not page.get_by_text(t, exact=True).count():
            errors.append(f"/ilan/smokejob1: '{t}' görünmedi")
    if page.get_by_text("Sunucu tarayıcısında doldur").count():
        errors.append("/ilan/smokejob1: kaldırılan 'Sunucu tarayıcısında doldur' hâlâ var")
    current["route"] = "/ilan/smokejob2 paket yok"
    page.goto(web + "/ilan/smokejob2", wait_until="networkidle")
    page.get_by_role("button", name="Hazırla", exact=True).wait_for(timeout=15000)

    current["route"] = "/basvurular aşama"
    page.goto(web + "/basvurular", wait_until="networkidle")
    for t in ("Başvuruldu", "Mülakat"):
        if not page.get_by_text(t, exact=True).count():
            errors.append(f"/basvurular: '{t}' grubu yok")
    page.get_by_role("button", name="Örnek Yazılım A.Ş., Junior Backend Geliştirici").click()
    page.get_by_role("radio", name="Yanıt geldi").click()
    page.wait_for_timeout(1500)
    check(page, "/basvurular aşama değişti", errors, "basvurular_asama")
    if not page.get_by_text("Yanıt geldi", exact=True).count():
        errors.append("/basvurular: aşama değişikliği listeye yansımadı")

    current["route"] = "/saglayicilar etkileşim"
    page.goto(web + "/saglayicilar", wait_until="networkidle")
    page.get_by_role("button", name="CV", exact=True).first.click()
    page.wait_for_timeout(800)
    page.get_by_text("Smoke sağlayıcı", exact=True).last.click()
    page.wait_for_timeout(500)
    page.screenshot(path=str(SHOTS / "saglayicilar_sheet.png"))
    page.get_by_text("yüksek", exact=True).last.click()
    page.get_by_label("Model", exact=True).first.fill("gpt-x")
    page.get_by_role("button", name="Kaydet").last.click()
    page.wait_for_timeout(1500)
    check(page, "/saglayicilar görev ataması", errors, "saglayicilar_atama")

    current["route"] = "/platformlar etkileşim"
    page.goto(web + "/platformlar", wait_until="networkidle")
    page.wait_for_timeout(800)
    for t in ("LinkedIn", "Indeed", "Kariyer.net"):
        if not page.get_by_text(t, exact=True).count():
            errors.append(f"/platformlar: '{t}' satırı yok")
    if not page.get_by_text("Sunucuda oturum yok, bağlan").count() and not page.get_by_text("Bağlı", exact=True).count():
        errors.append("/platformlar: sunucu durumu görünmedi")
    if page.get_by_text("Kaynaklar sayfasından").count():
        errors.append("/platformlar: eski yanlış yönlendirme metni")
    for t in ("Kaynaklar", "Önerilen iş alarmları"):
        if not page.get_by_text(t, exact=True).count():
            errors.append(f"/platformlar: '{t}' bölümü yok")
    check(page, "/platformlar", errors, "platformlar_detay")
    current["route"] = "/kaynaklar yönlendirme"
    page.goto(web + "/kaynaklar", wait_until="networkidle")
    page.wait_for_url("**/platformlar", timeout=10000)

    current["route"] = "/onay etkileşim"
    page.goto(web + "/onay", wait_until="networkidle")
    page.get_by_role("checkbox", name="Tümünü seç").click()
    if not page.get_by_role("button", name="Onayla ve gönder (1)").count():
        errors.append("/onay: seçimden sonra onay çubuğu çıkmadı")
    page.get_by_role("button", name="LinkedIn daveti").click()
    check(page, "/onay linkedin", errors, "onay_linkedin")
    page.get_by_role("button", name="Deneme taslağını düzenle").click()
    check(page, "/onay düzenle", errors, "onay_duzenle")
    page.context.close()


FIT_SHOTS = Path(os.environ.get("FIT_SHOTS", Path.home() / ".jcode/scratch/fit-ui/shots"))
REDESIGN_SHOTS = Path(os.environ.get("REDESIGN_SHOTS", Path.home() / ".jcode/scratch/redesign/shots"))


def theme_shots(br, web, api, token, errors):
    """Akış, İlan, Başvurular: 390x844 açık ve koyu."""
    REDESIGN_SHOTS.mkdir(parents=True, exist_ok=True)
    for scheme in ("light", "dark"):
        current = {"route": f"tema {scheme}"}
        ctx = br.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True,
                             has_touch=True, locale="tr-TR", service_workers="block", color_scheme=scheme)
        ctx.add_init_script(f"localStorage.setItem('tph_server', {json.dumps(api)});"
                            f"localStorage.setItem('tph_token', {json.dumps(token)});"
                            + ("" if scheme == "dark" else "localStorage.setItem('tph_intro_seen', '1');"))
        page = ctx.new_page()
        if scheme == "dark":
            page.goto(web + "/", wait_until="networkidle")
            page.get_by_text("Gönder’e sen basarsın.").wait_for(timeout=15000)
            page.screenshot(path=str(REDESIGN_SHOTS / "tanitim_dark.png"))
            page.get_by_role("button", name="Başla").click()
        page.on("pageerror", lambda e: errors.append(f"{current['route']}: pageerror: {e}"))
        for r, name in (("/", "akis"), ("/ilan/smokejob1", "ilan"), ("/ilan/smokejob2", "ilan_paketsiz"),
                        ("/basvurular", "basvurular"), ("/onay", "onay"), ("/ben", "ben"),
                        *[(r, shot_name(r)) for r in ROUTES if r not in ("/", "/basvurular", "/onay", "/ben")]):
            current["route"] = f"{r} ({scheme})"
            page.goto(web + r, wait_until="networkidle")
            page.wait_for_timeout(900)
            page.screenshot(path=str(REDESIGN_SHOTS / f"{name}_{scheme}.png"))
        page.goto(web + "/ilan/smokejob1", wait_until="networkidle")
        page.wait_for_timeout(700)
        page.screenshot(path=str(REDESIGN_SHOTS / f"ilan_tam_{scheme}.png"), full_page=True)
        # Uyum puanı: döküm (v2), eski yöntem kaydı ve Bugün sıralaması.
        FIT_SHOTS.mkdir(parents=True, exist_ok=True)
        current["route"] = f"uyum puanı ({scheme})"
        page.get_by_text("Uyum", exact=True).first.scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.screenshot(path=str(FIT_SHOTS / f"ilan_puan_{scheme}.png"))
        page.goto(web + "/ilan/smokejob3", wait_until="networkidle")
        page.get_by_role("button", name="Yeniden puanla").first.wait_for(timeout=15000)
        page.screenshot(path=str(FIT_SHOTS / f"ilan_eski_{scheme}.png"))
        page.goto(web + "/", wait_until="networkidle")
        page.get_by_text("ilanı yeniden puanla", exact=False).first.wait_for(timeout=15000)
        page.get_by_text("Tümü", exact=True).first.click()
        page.wait_for_timeout(600)
        page.screenshot(path=str(FIT_SHOTS / f"bugun_{scheme}.png"), full_page=True)
        ctx.close()
        wctx = br.new_context(viewport={"width": 1440, "height": 900}, locale="tr-TR", service_workers="block",
                              color_scheme=scheme)
        wctx.add_init_script(f"localStorage.setItem('tph_server', {json.dumps(api)});"
                             f"localStorage.setItem('tph_token', {json.dumps(token)});localStorage.setItem('tph_intro_seen', '1');")
        wp = wctx.new_page()
        wp.on("pageerror", lambda e: errors.append(f"masaüstü ({scheme}): pageerror: {e}"))
        for r, name in (("/", "masaustu_akis"), ("/basvurular", "masaustu_basvurular")):
            wp.goto(web + r, wait_until="networkidle")
            wp.wait_for_timeout(1200)
            wp.screenshot(path=str(REDESIGN_SHOTS / f"{name}_{scheme}.png"))
        wctx.close()


def wizard(br, web, api, token, errors):
    current = {"route": "/kurulum adım 1"}
    page = new_page(br, errors, current, {"tph_server": api, "tph_token": token})
    page.goto(web + "/kurulum", wait_until="networkidle")
    check(page, current["route"], errors, "kurulum_1")
    for i in range(3):
        skip = page.get_by_role("button", name="Şimdilik atla")
        if skip.count():
            skip.first.click()
        else:
            errors.append(f"/kurulum adım {i + 1}: ilerlenemedi")
            break
        current["route"] = f"/kurulum adım {i + 2}"
        check(page, current["route"], errors, f"kurulum_{i + 2}")
    if page.get_by_role("button", name="Kurulumu bitir").count():
        n = page.get_by_role("switch").count()
        print(f"sihirbaz adım 4: {n} kaynak anahtarı")
        if n == 0:
            errors.append("/kurulum adım 4: kaynak listesi boş")
        else:
            page.get_by_role("switch").first.click()
            current["route"] = "/kurulum adım 4 (aç/kapa)"
            check(page, current["route"], errors)
        page.get_by_role("button", name="Kurulumu bitir").click()
        page.get_by_text("Önerilen", exact=True).first.wait_for(timeout=15000)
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
                              cwd=BACKEND, env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)]
    errors: list[str] = []
    srv = None
    try:
        wait_http(f"{api}/api/auth/status")
        st, res = http("POST", f"{api}/api/auth/login", {"email": EMAIL, "password": PASSWORD})
        assert st == 200, (st, res)
        token = res["token"]
        http("PUT", f"{api}/api/settings", {"collect_times": []}, token)
        http("GET", f"{api}/api/jobs/{'smokejob1'}/packet", token=token)  # packets tablosunu oluşturur
        http("GET", f"{api}/api/alerts", token=token)
        http("GET", f"{api}/api/queue", token=token)
        udir = data / "users" / "1"  # taşınan 1 numaralı hesabın dizini ve DB'si
        seed(udir / "tph.db", udir)

        dist = SCRATCH / "web"
        if os.environ.get("SKIP_EXPORT") != "1" or not dist.exists():
            subprocess.run(["npx", "expo", "export", "--platform", "web", "--output-dir", str(dist), "--clear"],
                           cwd=MOBILE, check=True, stdout=subprocess.DEVNULL)
        srv = serve(dist, web_port)
        wait_http(web)

        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            br = pw.chromium.launch()
            token2 = login_flow(br, web, api, errors) or token
            theme_shots(br, web, api, token2, errors)
            if os.environ.get("SHOTS_ONLY") == "1":
                br.close()
                return 0
            crawl(br, web, api, token2, errors)
            wizard(br, web, api, token2, errors)
            code = friends_flow(br, web, api, token2, errors)
            if code:
                second_user_flow(br, web, api, code, errors)
            br.close()
    finally:
        if srv:
            srv.shutdown()
        for p in procs:
            try:
                os.killpg(p.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        log.close()

    print("\n== SONUÇ ==")
    for e in errors:
        print("HATA", e)
    print(f"{len(errors)} hata. Ekran görüntüleri: {SHOTS}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
