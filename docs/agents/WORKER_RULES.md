# Çalışan Ajan Kuralları

Bu projede birden fazla ajan aynı çalışma dizininde paralel çalışır. Önce
`docs/automation_plan.md` ve `docs/api_contract.md` dosyalarını oku.

## Kesin yasaklar

- `git commit`, `git push`, `git stash`, `git reset`, `git checkout -- <dosya>` yok.
  Commit'i koordinatör atar.
- Gerçek mail gönderme; SMTP/IMAP'i testlerde sahte nesneyle değiştir.
- Gerçek bir sitede başvuru formu gönderme, "Submit / Başvur / Gönder" gibi son
  adım butonuna basma, bağlantı isteği/mesaj gönderme.
- Hiçbir siteye giriş yapma; `backend/data/browser_profile/` profilini kullanma.
- Gerçek veriye yazma: `backend/techpark_hunter.db`, `backend/data/**`. Testlerde
  `tmp_path` ya da kopya kullan. Okuyarak inceleme serbest.
- `.env` dosyasını okuma/yazdırma; sır değerlerini log'a, test çıktısına,
  yanıtına koyma.
- `~/Desktop/job` ve `~/Desktop/projects/my-portfolio` dizinlerine dokunma.
- Backend bağımlılığı ekleme (`uv add`). Gerekirse koordinatöre mesaj at. Ön
  yüklü olanlar: anthropic, openai, google-genai, pypdf, cryptography,
  argon2-cffi, python-multipart, pyjwt, pywebpush, httpx, mcp (2.x, `FastMCP`
  yerine `mcp.server.mcpserver.MCPServer`).

## Paylaşılan dosyalar

`backend/app/main.py`, `backend/app/config.py`, `backend/app/api/deps.py`,
`backend/pyproject.toml`, `README.md`: başka ajanlar da düzenliyor olabilir.
- Düzenlemeden hemen önce dosyayı yeniden oku.
- Sadece küçük, hedefli `edit` değişiklikleri yap; dosyanın tamamını yeniden yazma.
- Kendi router'ını `main.py`'ye tek satırla ekle; tablo oluşturmayı kendi
  `init()` fonksiyonunda yap ve lifespan'e tek satırla ekle.

## Sahiplik

| Hat | Sahip olduğu yerler |
|---|---|
| `core-ai` | `backend/app/ai/` (yeni alt paketler), `backend/app/knowledge/`, `backend/app/ats/` (kural motorunu sinyale çevirme), ilgili route dosyaları |
| `sources` | `backend/app/jobs/`, `backend/app/scraping/`, `backend/app/automation/browser.py`, `backend/app/alerts/`, `docs/teknokentler.md` |
| `platform` | `backend/app/platform/` (auth, secrets, settings, push, scheduler, retention, import/export, applications), `deploy/`, `README.md` kurulum bölümü |
| `ui` | `mobile/` tamamı (web + Android) |

## Hatlar arası arayüzler

- **Sırlar ve ayarlar (`platform` sahibi):** `backend/app/platform/secrets.py`
  içinde `SecretStore` (`get(name) -> str | None`, `set(name, value)`,
  `delete(name)`, `names() -> list[str]`), `backend/app/platform/settings.py`
  içinde `get_setting(key, default=None)`, `set_setting(key, value)`.
  `platform` bunları ilk iş olarak yazar. Diğer hatlar bu imzalara göre kod
  yazar; dosya henüz yoksa testlerde aynı imzalı sahte nesne kullanır.
- **Tarayıcı profili (`sources` sahibi):** `backend/app/automation/browser.py`
  içinde `async with browser_session(headless: bool | None = None) as context`
  kalıcı profil (`settings.BROWSER_PROFILE_DIR`), aynı anda tek kullanım için
  kilitli. Sunucuda Xvfb ile görünür mod; ARM'da Chromium.
- **Yapay zeka çağrısı (`core-ai` sahibi):** `backend/app/ai/router.py` içinde
  `await run_task(task: str, system: str, prompt: str, schema: dict | None)`.
  Arama Profili ve Hayat Belgesi bağlamını kendisi ekler. Sağlayıcı atanmadıysa
  `ProviderNotConfigured` fırlatır.

## Faz 3: sahiplik ve hatlar arası arayüzler

| Hat | Sahip olduğu yerler |
|---|---|
| `apply` | `backend/app/apply/` (paket, CV üretimi, form doldurucu, güvenli tıklama/doldurma, başvuran bilgileri), `backend/app/live/` (canlı görünüm, oturumlar), ilgili route'lar; arayüzde `JobDetail.jsx`, `Live.jsx`, `Sources.jsx` (giriş butonları), başvuran bilgileri ekranı |
| `outreach` | `backend/app/outreach/` (İK bulma, taslaklar, onay kuyruğu, gönderici, gelen kutusu), ilgili route'lar; arayüzde `Queue.jsx` ve gelen kutusu/outreach ayarları |
| `mcp` | `backend/app/mcp/`, README'nin MCP bölümü; arayüzde yeni `McpConnect.jsx` sayfası |

Paylaşılan (küçük hedefli edit, önce yeniden oku): `main.py`, `config.py`,
`mobile/src/api/`, `mobile/app/_layout.tsx`, `mobile/src/ui/Sidebar.tsx`,
`docs/api_contract.md` (her hat kendi bölümünü günceller),
`backend/app/platform/retention.py` (yalnızca `apply`, küçük edit).
Arayüz değişikliklerinde mevcut tasarım sistemine (`index.css`, `components/ui.jsx`)
uy; `VITE_USE_MOCKS=1` modu çalışmaya devam etsin (yeni uç noktalar için mock ekle).

**Hazır olanlar (Faz 2):**
- `app.ai.router.run_task(task, system, prompt, schema=None, *, lang=None, knowledge_query=None, max_tokens=2048)`;
  görevler: evaluate, cv, cover_letter, answers, outreach, alerts, enrich, validate.
- `app.ai.grounding.finalize_text(text, kind, lang, context="") -> {"text", "grounding", "style", "passed"}`:
  üretilen her metin (CV maddeleri, cover letter, serbest cevaplar, mail, davet notu)
  kullanıcıya gösterilmeden önce bundan geçer.
- `app.automation.browser.browser_session(headless=None)` kalıcı profil, kilitli;
  `BrowserBusy`, `human_pause`, `human_scroll`, `is_login_wall`, `session_state(site)`.
- `app.cv.render.render_pdf(...)`, `app.cv.inventory.CvDocument` (tek sayfa PDF).
- `app.platform.push.send_push(title, body, url="/")`,
  `app.platform.scheduler.register_job(name, coro_fn, times=None, interval=None)`,
  `app.platform.applications.insert_records([{company, position, channel, location, applied_at, status, notes, source_ref, cv_path}])`,
  `app.platform.retention.register_sent_hook(fn(path) -> bool)`,
  `app.platform.settings.get_setting(key, default)`, `get_secret_store()`.
- `app.email.service.EmailService`, `app.email.history.blocked_reason(...)`,
  `record_sent(...)`, `app.email.checks` (şüpheli adres kuralları),
  `app.alerts.reader` (Gmail IMAP bağlantısı, `gmail_credentials()`).

**Faz 3'te `apply`'ın diğer hatlara verdiği arayüz** (`backend/app/apply/packets.py`):
- `get_packet_for_job(job_id) -> dict | None` (son paket; yoksa None)
- `async ensure_packet(job_id) -> dict` (yoksa üretir, bitene kadar bekler)
- Paket sözlüğü en az: `{id, job_id, status, lang, cv_path, cover_letter, answers, company, title, created_at, applied_at}`.
`outreach` bu modül henüz yoksa testlerde aynı imzalı sahte nesne kullanır.

**Canlı görünüm ve tarayıcı paylaşımı:** sunucuda tek tarayıcı profili var.
Canlı oturum (form doldurma ya da giriş) açıkken `browser_session` kilidi
oturumda kalır; toplayıcılar ve LinkedIn davet gönderimi `BrowserBusy` alıp
sonra tekrar dener. Canlı oturum boşta kalınca (varsayılan 15 dk) kapanır.

## Faz 5: Expo mobil uygulama ve kalan işler

Tek istemci `mobile/` altındaki Expo (React Native) uygulaması: Android APK
ve web (masaüstü, iPhone Safari) aynı koddan derlenir. Eski Vite arayüzü
(`frontend/`) kaldırıldı; geniş ekran düzeni `mobile/src/lib/layout.ts`
(`useWide`) ve `mobile/src/ui/Sidebar.tsx` ile gelir.

| Hat | Sahip olduğu yerler |
|---|---|
| `mobile-core` | `mobile/` tamamı (iskelet, tasarım sistemi, API istemcisi, ekranlar); `mobile-live` başlayınca `mobile/src/features/live/` ve `mobile/src/features/push/` hariç |
| `mobile-live` | `mobile/src/features/live/`, `mobile/src/features/push/`, bunları bağlayan rota dosyaları (`mobile/app/canli/`) |
| `backend-f5` | `backend/app/platform/` (push, applications, backup), `backend/app/apply/live*` yalnızca oturum türü alanı için, `deploy/` |

**Sözleşme backend'dir.** Mobil istemci her yanıtı Zod ile doğrular; biçimi
`docs/api_contract.md` ve gerçek backend belirler, mock değil. Mobil ekranlar
gerçek backend'e karşı denenir (scratch DB kopyası, `mobile/scripts/smoke_real.py`).

**Bildirim (backend-f5 yazar, mobile-live tüketir):**
- `POST /api/push/devices {token, platform: "android"|"ios", app_version}`,
  `DELETE /api/push/devices/{token}`. Token cihazın yerel FCM token'ıdır
  (`expo-notifications` `getDevicePushTokenAsync`). Expo push servisi kullanılmaz,
  Expo hesabı gerekmez.
- Gönderim mevcut `send_push(title, body, url)` içinden: Web Push'a ek olarak FCM
  HTTP v1. Firebase hizmet hesabı JSON'u SecretStore'da `fcm_service_account`;
  yoksa FCM atlanır, hata vermez. Geçersiz token (UNREGISTERED) silinir.
- Her bildirim ayrıca `notifications` tablosuna yazılır:
  `GET /api/notifications?since=` (uygulama açıkken ve açılışta okunur; FCM
  kurulmamışsa tek kaynak budur), `POST /api/notifications/read {ids}`.
- `url` alanı uygulama içi yol: `/ilan/{job_id}`, `/canli/{session_id}`, `/onay`.

**Uygulama sürümü:** `GET /api/app/version` -> `{version, apk_url, notes}`
(sunucudaki `deploy/apk/latest.json`'dan okunur). Uygulama açılışta kontrol
eder, yeni sürüm varsa indirme bağlantısı gösterir.

**Canlı oturum türü:** `GET /api/live/{id}` yanıtında `kind: "apply"|"login"`
ve `site`. "Başvur'a sen bas" şeridi yalnızca `apply` için gösterilir.

## Faz A: çok kullanıcılı çekirdek (arkadaş grubu)

Kararlar (kullanıcı, 2026-12-08): uygulamayı yalnızca Tuna ve arkadaşları kullanır, kayıt
davetle olur. Platformlar Android ve masaüstü eklentisi (web paneli yok, mevcut web
Faz C'ye kadar dokunulmadan kalır). Her kullanıcı kendi ücretli yapay zeka hesabını
bağlar, ortak kota yok. Ad "TechPark Hunter" kalır. Ayrıntı: docs/research/2026-12-urun-tasarimi.md.

Sahiplik: `tenancy` (backend/, docs/api_contract.md), `mobile-auth` (mobile/).

### Veri yerleşimi
- Kullanıcı başına ayrı SQLite dosyası ve veri dizini: `DATA_DIR/users/<user_id>/`
  (`tph.db`, profil, Hayat Belgesi, başvuran bilgileri, CV envanteri, paketler, outbox,
  tarayıcı profili). Bütün mevcut tablolar bu dosyada kalır; sorgular `user_id`
  süzgecine muhtaç değildir, yalıtım dosya düzeyindedir.
- Ortak dosya `DATA_DIR/shared.db`: kullanıcılar, davetler, oturum belirteçleri,
  MCP OAuth kayıtları, ortak ilan dizini ve ana firma listesi.
- İstek bağlamı: belirteçten çözülen kullanıcı bir ContextVar'a yazılır; DB ve veri
  dizini çözücüleri (`app/platform/db.py` ve `settings` kullanan her yer) bu bağlamı
  izler. Bağlamsız çalışan kod (zamanlayıcı, betik) kullanıcıları dolaşıp bağlamı
  kendisi kurar. Bağlam yokken kullanıcıya ait veriye erişim hata verir, sessizce
  ortak dizine düşmez.
- Ortak toplayıcılar (teknokent, RemoteOK, WWR ve diğer herkese açık kaynaklar) bir kez
  çalışır, ortak dizine yazar, sonra her kullanıcının veritabanına mevcut upsert
  kurallarıyla (kullanıcı alanları korunur) dağıtılır. Kişisel kaynaklar (iş alarmı
  maili, oturumlu toplayıcılar) doğrudan kullanıcının veritabanına yazar.

### Kimlik sözleşmesi
- `GET /api/auth/status` -> `{"initialized": bool, "setup_code_required": bool, "registration": "invite"}`
- `POST /api/auth/setup {setup_code, email, name, password}` -> `{token, expires_at, user}`; ilk yönetici.
- `POST /api/auth/login {email, password}` -> `{token, expires_at, user}`. Geçiş dönemi: `email`
  verilmezse yalnızca yönetici (ilk kullanıcı) için şifreyle giriş kabul edilir (1.0.x uygulamaları).
- `POST /api/auth/register {invite_code, email, name, password}` -> `{token, expires_at, user}`;
  davet tek kullanımlık, 7 gün geçerli; e-posta benzersiz, küçük harfe çevrilir.
- `GET /api/auth/me` -> `{"id", "email", "name", "is_admin", "created_at"}`
- `POST /api/auth/logout` (aynen), `POST /api/auth/password {current_password, new_password}`.
- `user` nesnesi her yerde `GET /api/auth/me` biçimindedir.
- Yönetici: `POST /api/admin/invites {note?}` -> `{code, note, created_at, expires_at, used_by: null}`,
  `GET /api/admin/invites` -> liste, `DELETE /api/admin/invites/{code}`,
  `GET /api/admin/users` -> `[{id, email, name, is_admin, created_at, last_seen}]`,
  `DELETE /api/admin/users/{id}` (kendini silemez). Yönetici olmayan 403.
- Hesap: `DELETE /api/account {password}` -> kullanıcının dizini ve hesabı silinir (yönetici kendini
  silemez). Mevcut dışa/içe aktarma uçları aynen kalır, yalnızca isteği yapan kullanıcının verisini kapsar.
- Diğer bütün uçların istek/yanıt biçimi DEĞİŞMEZ; yalnızca belirtecin sahibi olan kullanıcının
  verisini görür. WebSocket canlı görünüm ve MCP belirteçleri de kullanıcıya bağlıdır.

### Taşıma
- `scripts/migrate_to_multiuser.py --email ... --name ... [--apply]` (varsayılan kuru çalışma):
  mevcut tek kullanıcılı kurulumu 1 numaralı yönetici hesabına taşır. Mevcut şifre özeti korunur
  (Tuna aynı şifreyle girer), veritabanı ve veri dosyaları `users/1/` altına taşınır, ortak dizin
  oluşturulur. İdempotent; ikinci çalıştırma bir şey değiştirmez. Önce yedek alır.

## Faz B1: platform bağlantıları (giriş)

Bulgular (koordinatör, 2026-12-08, sunucu tarayıcısından): LinkedIn, Kariyer.net, Youthall ve Secretcv
sunucudan açılıyor (200). Indeed her sayfada 403 "Ek Doğrulama Gerekiyor" veriyor: telefonda alınan
`cf_clearance` IP'ye bağlı, sunucuya aktarmak işe yaramaz. LinkedIn çerez aktarımı çalışıyor (feed açık),
ama sunucudaki kontrol tek seferlik bir Playwright hatasında "doğrulanamadı" diyor.

Sahiplik: `login-backend-b1` (backend/, docs/api_contract.md), `login-mobile-b1` (mobile/).

### Sözleşme
- `GET /api/live/sites` her öğeye ek alanlar (mevcutlar aynen): `server_reachable: bool` (Indeed false),
  `phone_collect: bool` (Indeed true), `check: "server" | "phone" | "none"`.
- `GET /api/live/sites/status` -> `[{site, cookies_present: bool, last_check: {at, logged_in: bool|null, reason}|null}]`
  (tarayıcı açmaz; son kontrol sonucu kullanıcı DB'sinde saklanır).
- `POST /api/live/sites/{site}/check` -> `{site, logged_in: bool|null, reason}`; tarayıcıyla kontrol eder,
  geçici hatada bir kez yeniden dener; sonucu saklar. `reason`: verified | not_logged_in | blocked | no_check | error.
- `POST /api/live/cookies` yanıtı aynen; içindeki kontrol de yeniden denemeli ve `last_check`'i yazar.
- `GET /api/jobs/phone-sources` -> `[{site: "indeed", urls: [arama sonuç adresi, ...], max_per_url: 30}]`
  (kullanıcının Arama Profili / kaynak ayarındaki sorgu ve şehirlerden üretilir; telefon bu adresleri kendi
  tarayıcısında açıp ilanları çıkarır).
- `POST /api/jobs/ingest {site, jobs: [{external_id, title, company, location?, url, description?, posted_at?}]}`
  -> `{received, created, updated, skipped}`; en fazla 200 ilan; kullanıcının DB'sine mevcut iş kayıt ve
  puanlama hattıyla yazılır (kaynak `<site>_phone`), aynı external_id tekrar gelirse günceller.

## Kod ilkeleri

- Kullanıcı tercihleri (şehir, maaş, başlangıç, hariç şirketler, yazım tarzı)
  koda gömülmez; Arama Profili prompt'undan gelir.
- Güvenlik değişmezleri `docs/automation_plan.md` içindeki "Kodla garanti
  edilenler" listesidir; her biri için test yaz.
- Kişisel veri içeren dosyalar (`backend/data/**`) repoya girmez; örnekler
  sahte kişiyle yazılır. Kişinin geçmişinde olmayan bilgi üretme; fixture'larda
  gerçek kişiye ait iddia uydurma.
- Arayüz ve hata mesajları Türkçe.

## Bitirirken

- `cd backend && uv run pytest -q` tamamen geçmeli (arayüz için
  `cd mobile && npx tsc --noEmit && npx jest`).
- Koordinatöre rapor: değişen/eklenen dosyalar, uç noktalar, testler, bilinen
  eksikler, kullanıcının yapması gerekenler.
