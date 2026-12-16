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

## Faz B: doldurma motoru, Android uygulama içi tarayıcı, oturum tazeleme

Bulgular (koordinatör, 2026-12-08):
- Telefondaki WebView çerezleri uygulama güncellemesinde silinmez. Sunucu tarayıcı profili kalıcı volume'de.
- Sunucuya aktarılan çerezler `expires` olmadan ekleniyor (Android CookieManager yalnız name=value verir).
  Profilde oturum çerezi olarak duruyorlar (li_at is_persistent=0). Bir yeniden başlatmada kaldılar ama buna
  güvenilmez.
- LinkedIn bugün birkaç kontrolden sonra sunucu IP'sine `/feed`'de 429 verdi. Sunucudan LinkedIn seyrek yoklanır.
- Android CookieManager uygulama içinde tektir: Platformlar'da yapılan girişler uygulama içi tarayıcıda da geçerli.
- Sunucu tarayıcısı ve canlı görünüm bu fazda KALIR. Kaldırılmaları telefonda uçtan uca denemeden sonra ayrı adım.

### Sahiplik
| Hat | Yerler |
|---|---|
| `engine` | `engine/` (yeni, repo kökü), `mobile/src/features/browser/engine.generated.ts` (yalnız build betiği yazar) |
| `android-browser` | `mobile/modules/tph-browser/`, `mobile/src/features/browser/` (generated dosya hariç), `mobile/app/tarayici/` |
| `backend-b` | `backend/`, `docs/api_contract.md` |
| `mobile-b` | `mobile/` içinde kalan her şey; sürüm 1.3.0 / versionCode 5 |

Ortak dosyalar: `mobile/package.json`, `mobile/app.config.ts`, `mobile/app/_layout.tsx`. Düzenlemeden hemen önce
yeniden oku, küçük hedefli edit yap, diğer mobil hatta DM ile haber ver. Bağımlılık `npx expo install` ile.
Gradle derlemesi ve emülatör yalnız `android-browser` hattında (bilgisayar yükü, tek emülatör). Diğer hatlar
cihazda deneme gerekiyorsa ona DM atar.

### Motor protokolü (engine <-> host)
Taşıyıcı Android'de `tphBridge`: WebMessageListener ile her çerçeveye (iframe dahil) konan nesne.
`tphBridge.postMessage(string)` ve `tphBridge.onmessage = (e) => ...` (e.data string). Faz C'de masaüstü
eklentisi aynı mesajları kendi kanalıyla taşır, bu yüzden motor taşıyıcıdan bağımsız bir `Transport` arayüzü kullanır.
Mesajlar JSON `{v: 1, type, ...}`.

Motor -> host:
- `hello {frame: {url, top}, ats: string|null, form: {fields, file_inputs}|null, open_links?: [{text, href}]}`:
  çerçeve yüklenince ve form bulununca (DOM değişiminde en fazla saniyede bir). `open_links` yalnız form yokken,
  en çok 3: görünür, mutlak http(s), farklı sayfaya giden `<a href>` ve metni OPEN_WORDS ile eşleşen bağlantılar.
  Motor bunlara tıklamaz; host "Başvuru sayfasını aç" düğmesi olarak gösterir.
- `fill_result {filled: [{key, label, source}], missing: [{key, label, type, required, options?}],
  skipped: [{key, label, reason: "sensitive"|"marketing"|"unknown"}], files: [{key, kind: "cv"|"cover_letter", ok}]}`.
- `questions {items: [{key, label, type, required, options?}]}`: motorun cevaplayamadığı sorular.
- `step {index, total?, final}`: çok adımlı formda; `final: true` Gönder adımı.
- `submit_observed {url, ats, evidence: "submit_click"|"form_submit"|"success_text"|"url_change",
  edited: [{question, value}]}`: kullanıcı Gönder'e bastı ya da başarı sayfası göründü. `edited`, kullanıcının
  değiştirdiği ya da kendisi doldurduğu metin cevaplarıdır (şifre, TC, dosya asla).
- `easy_apply_ready {snapshot_hash, summary: {company?, title?, steps, fields_filled, cv_file?}}`: yalnız LinkedIn
  Easy Apply, mod açıkken, bütün adımlar doldurulup son adıma gelinince.
- `easy_apply_invalidated {reason: "changed"}`: `easy_apply_ready`'den sonra sayfada input/change olunca, bir kez.
  Host onay kartını hemen geçersiz gösterir.
- `easy_apply_result {ok, reason?}`, `error {message}`.

Host -> motor:
- `fill {profile, packet, files: [{kind, name, mime, base64}], saved_answers, options: {easy_apply: bool}}`.
- `answers {items: [{key, value|null}]}`.
- `easy_apply_submit {approval_id, snapshot_hash, expires_at}`: motor hash'i yeniden hesaplar. Eşleşmiyorsa,
  süresi geçtiyse ya da `easy_apply_ready`'den sonra sayfada herhangi bir input/change olduysa tıklamaz ve
  `easy_apply_result {ok: false, reason}` döner. Tek kullanımlık.

### Motor kuralları (kodla, ayarla gevşetilemez)
- `backend/app/apply/safety.py`'deki kelime listeleri ve kurallar motora taşınır (`engine/src/rules.json`).
  Bir test bu listelerin Python dosyasıyla aynı kaldığını denetler.
- Gönder/son adım butonu tıklanmaz. Tek istisna: LinkedIn Easy Apply adaptöründe, onay nesnesi isteyen tek bir
  fonksiyon. `.click(`, `requestSubmit`, `.submit(`, click olayı üretme yalnız `engine/src/safe.ts`'te geçer;
  statik tarama testi bunu kanıtlar. İleri adım butonları (NEXT_WORDS) tıklanabilir. Bilinmeyen buton tıklanmaz.
- Şifre ve TC alanları doldurulmaz. Pazarlama/bülten kutuları işaretlenmez, işaretliyse kaldırılır.
- Değer yazma React/Vue uyumlu: yerel value setter + input/change/blur olayları.
- Dosya: DataTransfer ile File. `accept` uyuşmazsa atlanır ve `missing`'e düşer.
- Kaynak sırası: adaptör/profil alanı, kayıtlı cevap, paket cevabı, sunucu cevabı. Hiçbiri yoksa alan boş kalır
  ve sayfa düzenini bozmayan sarı bir çerçeveyle işaretlenir.
- Motor sayfadan dışarı yalnız form etiketlerini/sorularını ve kullanıcının düzelttiği cevapları gönderir.
- Adaptörler: Greenhouse, Lever, Ashby, Workable, SmartRecruiters, Workday, Kariyer.net, Youthall, LinkedIn Easy
  Apply ve genel form eşleme. Testler kaydedilmiş gerçek formlarla (herkese açık sayfalar). Giriş isteyen
  formlar (Kariyer.net, Youthall, LinkedIn, Workday) için yapıyı taklit eden sentetik fixture, raporda
  "gerçek sitede doğrulanmadı" diye işaretli.
- Derleme: `cd engine && npm run build` tek IIFE paket üretir ve `mobile/src/features/browser/engine.generated.ts`
  dosyasını yazar (`export const ENGINE_SOURCE: string`, `export const ENGINE_VERSION: string`). Bir test
  generated dosyanın güncel olduğunu denetler.

### Backend uçları
- `GET /api/fill/profile` -> başvuran bilgileri (applicant şeması: ad parçaları, e-posta, telefon, şehir, ülke,
  posta kodu, bağlantılar). Sır yok.
- `GET /api/jobs/{job_id}/fill-context` -> `{job: {id, title, company, url, apply_url, source},
  packet: {id, status, lang, cover_letter, answers: [{question, answer}], cv_url}|null,
  saved_answers: [{id, question, value}], easy_apply: {enabled, remaining_today, min_interval_sec}}`.
  `cv_url` = `/api/packets/{id}/cv.pdf`.
- `POST /api/fill/answers {job_id?, url, lang?, questions: [{key, label, type, required, options?}]}` ->
  `{answers: [{key, value: string|null, source: "saved"|"packet"|"ai"|"none"}]}`. En fazla 30 soru. Yapay zeka
  görevi `answers`, metin `finalize_text`'ten geçer. Dayanaksız cevap null. Seçenekli soruda değer yalnız
  seçeneklerden biri ya da null. Sağlayıcı yoksa saved/packet dışındakiler null, hata değil.
- `GET /api/fill/saved-answers`, `POST /api/fill/saved-answers {items: [{question, value}]}` (normalize edilmiş
  soru anahtarıyla upsert; şifre/TC benzeri sorular reddedilir), `PATCH` ve `DELETE /api/fill/saved-answers/{id}`.
- `POST /api/applications/observed {job_id?, url, company?, title?, ats?, evidence, via: "in_app"|"easy_apply"}`
  -> `{ok, application_id, duplicate}`. İş ve paket applied olur, başvuru geçmişine yazılır. Aynı iş tekrar
  gelirse `duplicate: true`, yeni kayıt yok.
- Easy Apply ayarları: `easy_apply_enabled` (varsayılan false), `easy_apply_daily_limit` (10, kod üst sınırı 25),
  `easy_apply_min_interval_sec` (180, alt sınır 60).
  `POST /api/easy-apply/approvals {job_id?, url, company?, title?, snapshot_hash}` -> `{approval_id, expires_at}`
  (120 sn). 403 mod kapalı, 429 `{detail, retry_after}` günlük sınır ya da aralık, 409 bu ilana ya da firmaya daha
  önce başvuruldu. Sayaç onay verilince düşer.
  `POST /api/easy-apply/approvals/{id}/result {snapshot_hash, ok, reason?}`: tek kullanımlık, hash farklıysa 409,
  `ok` ise `observed` ile aynı yoldan kayıt (`via: "easy_apply"`).
- `POST /api/jobs/save-url {url, title?, text?}` (paylaş menüsü) -> `{job_id, created}`. Herkese açık sayfayı sunucu
  bir kez çeker (10 sn, 2 MB, JSON-LD JobPosting). LinkedIn, Indeed, Kariyer.net, Secretcv sayfalarını çekmez,
  paylaşılan başlık/metni kullanır. Kaynak `shared`, değerlendirmeye normal yoldan girer.
- Oturum tazeleme:
  - Çerez aktarımında `expires` gelmeyen çereze şimdi + 365 gün.
  - `POST /api/live/sites/{site}/check`: son kontrol LinkedIn için 15 dk'dan, diğerleri için 2 dk'dan yeniyse tarayıcı
    açmadan son sonucu döner (`cached: true`).
  - HTTP 429 -> `reason: "rate_limited"`, `logged_in: null`, yeniden deneme yok.
  - Günlük tazeleme işi (kullanıcı kapsamı): `check: "server"` olan ve çerezi aktarılmış her site için günde en
    fazla bir kez, 09:00-22:00 arası rastgele saatte. Son 20 saatte doğrulanmış kontrol varsa atlanır.
    Doğrulanmıştan `not_logged_in`'e geçişte bir kez push: "{label} bağlantısı koptu. Platformlar'dan yeniden
    bağlan.", url `/platformlar`. `rate_limited` gelirse o site 24 saat yoklanmaz.
  - `GET /api/live/sites/status` öğelerine `needs_reconnect: bool`.

### Mobil
- Uygulama içi tarayıcı: rota `/tarayici?job_id=&url=` (`android-browser`). Yerel modül AndroidX WebKit
  `addDocumentStartJavaScript` + `addWebMessageListener` (izinli kökenler `*`), üçüncü taraf çerezleri açık,
  `nav.ts` kuralları (http dışı şemalar engellenir, yeni pencereler aynı görünümde). Özellik desteklenmiyorsa
  yalnız üst çerçeveye enjeksiyon ve ekranda bunu söyleyen bir satır. Web hedefinde rota "Bu özellik Android
  uygulamasında" der ve ilanı yeni sekmede açar.
- Tarayıcı ekranı: başlık, geri, yenile, kapat. Altta doldurma paneli: dolan ve eksik alan sayısı, eksikler
  listesi, kopyalanabilir cevaplar ve ön yazı, "Gönder'e sen bas" şeridi. Easy Apply onay kartı: "Bu haliyle
  başvuruyorum", şirket, pozisyon, özet, [Onayla] [Vazgeç]. Onaydan sonra sayfada değişiklik olursa kart geçersiz.
  `submit_observed` -> `/api/applications/observed`, `edited` -> `/api/fill/saved-answers`.
- `mobile-b`: ilan detayında "Başvur" tarayıcı rotasına gider. Paylaş menüsü (Android text/plain, ilk http(s)
  adresi -> save-url -> ilan sayfası). Kayıtlı cevaplar ekranı. Ayarlarda Easy Apply anahtarı, günlük sınır, kalan
  hak ve LinkedIn sözleşmesi riskini söyleyen kısa açıklama. Push bağlantı listesine `/platformlar`.
- Telefonda oturum tazeleme (`mobile-b`): uygulama öne gelince, site başına en fazla 24 saatte bir, telefonda bağlı
  sitelerin oturumu gizli WebView ile kontrol edilir (mevcut Platformlar mantığı). Bağlıyken kopmuşsa yerel
  bildirim "{label} oturumu kapandı" -> `/platformlar`. Telefonda bağlı ama sunucuda `needs_reconnect` olan
  `server_reachable` sitede çerezler sunucuya sessizce yeniden gönderilir (Indeed asla).

## Faz C ve ekran yenileme (2026-12-09)

Kullanıcı ikisini birlikte istedi. Kapsam kararı (koordinatör):
- **Kalkanlar:** sunucu tarayıcısıyla form doldurma (`POST /api/packets/{id}/fill`, `app/apply/filler.py`), canlı ekran
  (`/api/live/{id}` WS, `app/live/sessions.py` oturum yöneticisi) ve uzaktan giriş (`POST /api/live/login`). Mobilde
  `/canli/[id]`, `features/live/`, "Sunucu tarayıcısında doldur" ve Kaynaklar'daki uzaktan giriş düğmesi.
- **Kalanlar (Faz D'ye kadar):** sunucu tarayıcısının kendisi (`browser_session`), oturum açarak çalışan toplayıcılar,
  çerez aktarımı, oturum kontrolü ve tazeleme, LinkedIn davet gönderici, `app/apply/safety.py` (motorun kural kaynağı).

### Sahiplik
| Hat | Yerler |
|---|---|
| `redesign` | `mobile/` tamamı, `docs/design/` |
| `extension` | `extension/` (yeni), `engine/src/transports/` ve motor testlerine küçük eklemeler |
| `backend-c` | `backend/`, `docs/api_contract.md` |

### Backend (`backend-c`)
- Yukarıdaki kalkan parçaları ve testlerini kaldır. `refresh.py` ve `auth.py` içindeki `live.sessions` bağımlılığını
  çöz (tarayıcı kilidi `browser_session` ile kalır). Kaldırılan uçlar 410 döner ve Türkçe kısa mesaj verir:
  "Bu özellik kalktı. Uygulamayı güncelle." (eski APK'lar çökmesin).
- `GET /api/jobs/lookup?url=` -> `{job_id|null}`: normalize URL ile kullanıcının ilanlarında arar (eklenti açık sekmeyi
  ilanla eşleştirir).
- Başvuru aşamaları: `applications` satırlarına türetilmiş `stage`: `applied | replied | interview | offer | rejected |
  withdrawn` (mevcut serbest metin durumlardan eşleme tablosuyla, bilinmeyen `applied`). `PATCH /api/applications/{id}
  {stage, note?}` aşamayı elle değiştirir, değişiklik `stage_changed_at` ile saklanır. Gruplu yanıtta grup aşaması
  en ileri aşama.

### Ekran yenileme (`redesign`)
- Önce `docs/design/2026-12-arayuz.md`: kısa tasarım yönü (ilkeler, yazı tipi, renk, aralık, bileşenler, ekran
  haritası). Token'lar `mobile/src/theme/tokens.ts` dosyasında tek yerde; eklenti aynı değerleri kullanır.
- Şablon görünümü yok: kart yığını, gradyan, emoji ikon, her şeyi saran gölgeli kutular, boş dolgu yazılar yok. Sakin,
  yoğun bilgi, net hiyerarşi, tek birincil eylem. Metinler kısa düz Türkçe, parantez içi açıklama yok.
- Bilgi mimarisi: Akış (bugünün uygun ilanları, neden uygun olduğu tek satırda), İlan (birincil eylem "Başvur", paket
  durumu, uygunluk gerekçesi), Başvurular (aşamalara göre: başvuruldu, yanıt, mülakat, teklif, ret; aşama elle
  değiştirilebilir), Onay, Ben. Canlı ekran ve uzaktan giriş kalkar, girişler yalnız Platformlar'dan.
- Sürüm 1.4.0 / versionCode 6.

### Eklenti (`extension`)
- WXT, MV3; Chrome ve Edge, mümkünse Firefox. TypeScript. Motor `engine/` paketinden, taşıyıcı `chrome.runtime`
  bağlantıları (çerçeve kimliği `sender.frameId`). Mesajlar Faz B protokolüyle aynı.
- Motor yalnız kullanıcı eylemiyle (yan panelde "Doldur") ya da bilinen başvuru alan adlarında (Greenhouse, Lever, Ashby,
  Workable, SmartRecruiters, Workday, linkedin.com/jobs, kariyer.net, youthall.com) çalışır. Sayfa içeriği dışarı
  gönderilmez, yalnız form etiketleri ve sorular (motor kuralı).
- Yan panel: giriş (sunucu adresi, e-posta, şifre, `/api/auth/login`), akış, ilan detayı ve "Aç ve doldur", açık
  sekmenin doldurma durumu (dolan, eksik, kopyalanabilir cevaplar), sekme bir ilanla eşleşmiyorsa "İlan olarak kaydet"
  (`save-url`), kayıtlı cevaplar. Easy Apply onayı yan panel kartı ve tarayıcı bildirimiyle. Gönder'e kullanıcı basar,
  `submit_observed` -> `/api/applications/observed`.
- Dağıtım: zip, sunucuda `/indir/` altında, "Geliştirici modu > Paketlenmemiş yükle" yönergesi. Mağaza kaydı sonra.

### Kullanıcı geri bildirimi (2026-12-09 07:23) ve ek sözleşme
Kullanıcı: renkler ve sıkışıklık kötü, uygulama karışık, alt sekmelerin ne işe yaradığı belli değil, Claude'u ekledi ama
Claude'un onun için ne yaptığı görünmüyor, "Başvur"a basınca sayfa açılıyor ama doldurmuyor (WWR ilanında: `apply_url`
ilanın WWR sayfası, form GitLab'ın sitesinde). Koyu tema kullanıyor, Linear ve Revolut'u beğeniyor.

- **Motor:** form yoksa `hello` mesajına `open_links: [{text, href}]` (en çok 3): metni OPEN_WORDS'e uyan, başka bir
  sayfaya giden `<a href>` bağlantıları. Motor bunlara tıklamaz; host kullanıcıya "Başvuru sayfasını aç" düğmesi
  gösterir, kullanıcı basınca WebView o adrese gider. Düğmeler ve form göndericiler `open_links`'e girmez.
- **Backend:**
  - Toplayıcı sitelerin (WWR, RemoteOK, Jobgether) ilanlarında `apply_url` gerçek başvuru adresine çözülür (ilan
    sayfasındaki başvuru bağlantısı), mevcut ilanlar için tek seferlik doldurma betiği.
  - Otomatik paket: değerlendirmeden sonra önerilen (apply) ya da eşiği geçen ilanlar için paket kendiliğinden
    hazırlanır; ayar `auto_packet_daily_limit` (varsayılan 5, 0 kapalı).
  - `GET /api/activity/today` -> `{date, provider: {label, ok}|null, evaluated, recommended, packets_ready,
    packets_generating, applied, pending_approvals, last_collect_at, items: [{kind, job_id?, text, at}]}`:
    yapay zekanın bugün ne yaptığının özeti, Akış'ın tepesinde gösterilir.
- **Mobil (`redesign`):** koyu tema öncelikli, Linear/Revolut sadeliği, daha az öğe ve daha çok boşluk. Sekmeler 3:
  "Bugün" (yapay zeka özeti + önerilen ilanlar + onayını bekleyenler), "Başvurularım", "Ben". Ayrı Onay sekmesi
  kalkar. Claude'un yaptığı her yerde adıyla görünür. "Başvur"da paket yoksa üretim başlatılır ve ilerleme
  gösterilir, hazır olunca CV forma eklenir. Tarayıcıda form yoksa açık bir mesaj ve `open_links` düğmesi.

### LinkedIn ve Indeed telefondan, arama planı (2026-12-09 08:31)
Kullanıcı: "LinkedIn'den de Indeed'den de ilan gelmiyor, yalnız WWR gibi sitelerden. Her güncellemede Platformlar'dan
LinkedIn'e, Indeed'e yeniden girmem gerekiyor." Sunucuda görülen: LinkedIn sunucu toplayıcısı `ERR_TOO_MANY_REDIRECTS`
(sunucudaki oturum ölü, hiç LinkedIn ilanı yok). Telefondan çerez alınıp Oracle'ın veri merkezi IP'sinden kullanılan
`li_at` LinkedIn tarafından iptal ediliyor; aynı belirteç telefonda da geçersiz kalıyor. Indeed telefondan 47 ilan
getirdi ama sorgular sabit ("backend developer", "java developer", Türkiye): çoğu İstanbul ofis ve kıdemli, yapay zeka
haklı olarak eledi. Koordinatör kullanıcının LinkedIn sunucu kaynağını kapattı.

- **LinkedIn yalnız telefonda.** Sunucu kullanıcının LinkedIn oturumunu hiçbir zaman kullanmaz: LinkedIn çerezleri
  sunucuya gönderilmez ve kabul edilmez (`/api/live/cookies` linkedin için 400 değil, `{ok:true, stored:false}` +
  açıklama; eski uygulamalar bozulmasın), sunucu LinkedIn kontrolü ve günlük tazeleme yok, sunucu profilindeki
  LinkedIn çerezleri tek seferlik betikle silinir. `SITES` linkedin: `server_reachable: false, phone_collect: true,
  check: "phone"`. Sunucu LinkedIn toplayıcısı varsayılan kapalı. LinkedIn davetleri (onay kuyruğu) sunucuda
  oturum olmadığı için taslak üretilmez; mevcut taslaklar düzgün hata verir.
- **Telefon toplama, LinkedIn:** gizli WebView'da LinkedIn'in herkese açık iş arama sayfaları (giriş gerektirmeyen
  `jobs-guest` liste ve ilan ayrıntısı), kullanıcının oturumu kullanılmaz ve oturuma dokunulmaz. Düşük hacim: sorgu
  başına en çok 2 sayfa, toplamda en çok 30 ilan ayrıntısı, istekler arası insan hızında bekleme, 429/999/doğrulama
  görülünce o günkü LinkedIn toplaması durur. Çıkarılan alanlar: başlık, şirket, konum, ilan adresi
  (`https://www.linkedin.com/jobs/view/<id>`), yayın zamanı, açıklama. Kaynak `linkedin_phone`.
- **Arama planı:** sorgular koda ya da sabit YAML'a gömülmez. `GET/PUT /api/search-plan` -> `{keywords: [..],
  places: [{name, mode: "office"|"remote"|"any"}], levels: ["intern"|"entry"|"junior"], posted_within_days,
  updated_at, source: "ai"|"user"}`. `POST /api/search-plan/suggest`: yapay zeka (görev `evaluate` sağlayıcısı)
  Arama Profili'nden planı önerir ve kaydeder; sağlayıcı yoksa 409. Arama Profili değişince plan "eski" işaretlenir.
  `GET /api/jobs/phone-sources` LinkedIn ve Indeed adreslerini plandan üretir: `[{site, urls, max_per_url}]`;
  seviye ve tarih süzgeçleri (LinkedIn `f_E`, `f_WT`, `f_TPR`; Indeed `explvl`, `fromage`, uzaktan) gerçek sayfada
  denenip doğrulanır. Plan boşsa eski davranış.
- **Mobil:** Ben > Arama Profili ekranında planın kısa hali ("Aranıyor: Backend, Java, Go. İzmir, Isparta, uzaktan.
  Yeni mezun ve junior."), düzenleme ve "Claude'a yeniden hazırlat". Platformlar: LinkedIn yalnız telefon satırı;
  her site için "Son toplama: 2 saat önce, 12 ilan". Bugün özetinde kaynak başına gelen ilan sayısı
  (`activity/today` `items` kind `collected` metni: "LinkedIn'den 12, Indeed'den 8 ilan geldi").

### İsteğe bağlı arama, kayıtlı ilanlar önce (2026-12-09 09:02)
Kullanıcı kararı (bütün kullanıcılar için, kişiye özel değil): arama ve yapay zeka işleri kendiliğinden sürekli çalışmaz,
kullanım hakkını hızlı bitiriyor. Koordinatör kullanıcıya sormadan kullanıcıya özel ayar/veri değiştirmez; çalışanlar da.

- **Arama yalnız istenince.** Bugün ekranında "Ara" düğmesi. Bir arama çalışması iki aşamalıdır:
  1. `saved`: kayıtlı ilanlar. Gmail iş alarmları o an okunur, telefonun yakaladığı bildirimler (aşağıda) ve daha önce
     kaydedilip henüz değerlendirilmemiş ilanlar Claude'a verilir. İnternette arama yapılmaz.
  2. `internet`: kayıtlılar bitince internette arama: sunucunun herkese açık kaynakları (WWR, RemoteOK, Jobgether vb.) ve
     telefonun LinkedIn/Indeed toplaması (arama planından), sonra yeni ilanların değerlendirmesi.
  Uygulama: `POST /api/search/runs {}` -> `{id, phase: "saved"|"internet"|"done", status: "running"|"waiting_phone"|
  "done"|"error", counts: {saved_found, saved_evaluated, internet_found, internet_evaluated, recommended}, started_at,
  finished_at?, error?}`; `GET /api/search/runs/latest`; `internet` aşamasında sunucu `waiting_phone` olur, telefon
  LinkedIn/Indeed toplamasını yapıp `POST /api/search/runs/{id}/phone-done {found}` ile bildirir (telefon toplaması
  yalnız bir arama çalışması içinde ya da bekleyen zamanlanmış çalışma için yapılır, uygulama açılışında kendiliğinden
  yapılmaz). Aynı anda tek çalışma (409). Kullanım sınırında çalışma durur ve `error` metni sınırı söyler.
- **Zamanlanmış arama ayarı:** `search_schedule: {enabled: false, times: ["09:00"]}` (Europe/Istanbul, en çok 3 saat),
  varsayılan KAPALI. Açıksa sunucu o saatlerde aynı çalışmayı başlatır; telefon aşaması uygulama açılınca bekleyen
  çalışma için tamamlanır. Eski zamanlanmış işler kalkar: günde 3 toplama, 15 dakikada bir değerlendirme, otomatik
  paket. Telefonun açılışta kendiliğinden LinkedIn/Indeed toplaması kalkar.
- **CV ve ön yazı yalnız istenince:** kullanıcı ilan için "Başvur" ya da "Hazırla" deyince. `auto_packet_daily_limit` ayarı
  ve otomatik paket kalkar (ayar uca gelirse yok sayılır).
- **Kayıtlı ilanlar yapay zekasız yakalanır:** Gmail alarmları periyodik okunabilir ama ayrıştırma deterministiktir, yapay
  zeka çağrısı yapılmaz; ilanlar `new` ve değerlendirilmemiş kalır. Bugün ekranı: "Kayıtlı 14 ilan var. Ara'ya basınca
  Claude bakar."
- **Telefon bildirimleri:** Android `NotificationListenerService` (yerel modül). Yalnız izin verilen iş uygulamalarının
  bildirimleri (LinkedIn, Indeed, Kariyer.net, Youthall, Glassdoor gibi; liste ayarda, kullanıcı açıp kapatır) cihazda
  okunur; diğer uygulamaların bildirimleri hiç saklanmaz ve cihazdan çıkmaz. Saklanan: paket, başlık, metin, zaman.
  `POST /api/alerts/notifications {items: [{package, app, title, text, posted_at}]}` (en çok 50, boyut sınırlı,
  tekrarlar aynı kayıt). `saved` aşamasında Claude (görev `alerts`) bu ipuçlarından iş/şirket/anahtar kelime çıkarır:
  tam ilan ise kayıt, değilse `internet` aşamasında ek arama sorgusu. İzin akışı: Bildirim erişimi ayarına yönlendirme;
  Android'in yan yüklenen uygulamalarda kısıtladığı ayar varsa resmi belgeye göre adım adım kısa yönerge. Outlook yok.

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

## Bildirim dinleyici derlemesi

Varsayılan APK bildirim dinleyicisiz derlenir. Dinleyicili derleme `TPH_NOTIFY_LISTENER=1` ile yapılır; tarayıcıdan kurarken Play Protect taraması bir kez kapatılır. Kullanıcıya `app_variant=notify` ayarıyla güncelleme olarak sunulur (`publish_apk.sh --notify-only`).

## Uyum puanı ve LinkedIn boş sonuç (2026-12-09 12:30)

Kullanıcı kararı: ilan puanı bir **uyum puanıdır**: ilanın istedikleri ile kullanıcının Hayat Belgesi (beceriler,
projeler, deneyim, eğitim, dil) karşılaştırılır. Kullanıcının istekleri (şehir, ofis/uzaktan, maaş, şirket, başlangıç)
puana GİRMEZ; bunlar puansız `notes` olarak yazılır ve yalnız `decision`'ı etkileyebilir. Başlangıç noktası 50; her
artı/eksi kalem puanı ve gerekçesiyle yazılır, toplamı kod hesaplar.

- `ai_eval` sürüm 2: `{score, score_version: 2, base: 50, breakdown: [{points, kind, text}], notes: [str], decision,
  reasons, reason, risks, evaluated_at}`. `points` tamsayı -25..+25, en çok 10 kalem; `kind` skill | experience |
  education | language | project | domain | other. `score = clamp(50 + toplam, 0, 100)` kodda. Artı kalem Hayat
  Belgesindeki somut bir gerçeğe, eksi kalem ilandaki somut bir isteğe dayanır. Ön süzgeç kayıtları (`by: prefilter`)
  aynen kalır.
- `GET /api/jobs?sort=fit`: sürüm fark etmeksizin yapay zeka puanı azalan, sonra değerlendirilmemişler (ATS puanı,
  tarih), en sonda ön süzgeç elenenleri. Varsayılan sıralama değişmez.
- `POST /api/jobs/evaluate {outdated: true, limit}`: puanı eski yöntemle (score_version yok) verilmiş, açık
  (skipped/applied değil) ilanları önceki puan sırasıyla yeniden puanlar. Yalnız kullanıcı basınca.
- Bugün: bütün görünümler puana göre sıralı. İlan: 50'den başlayan artı/eksi döküm ve puansız notlar.
- LinkedIn guest araması sonuç yoksa 200 ve boş gövde döner. Boş sonuç durdurma sebebi DEĞİLDİR; yalnız o sorgu
  atlanır. Durdurma yalnız 999, doğrulama/giriş sayfası ve art arda 429 kuralıyla. Cihazda kalmış `empty` kilidi yok
  sayılır.

## Hızlı arama (2026-12-10 08:30)

Kullanıcı: "Arama çok yavaş ya da takılı kalıyor." Ölçüm (çalışma 4): kayıtlı ilanlar 14 sn; internet aşaması 7,5 dk
(Kariyer.net tarayıcı toplaması yaklaşık 5,5 dk, başvuru adresi çözümü 1,5 dk, toplayıcılar sırayla); telefon ancak
internet aşaması bitince başladı ve LinkedIn + Indeed sırayla 10 dk+ sürdü; Claude bu sürede hiç çağrılmadı. Ekran
7,5 dk boyunca yalnız "İnternette aranıyor" dedi.

Sözleşme:
- Çalışma başlar başlamaz kayıtlı ilanlar aşamasından hemen sonra `status: "waiting_phone"` olur (eski uygulamalar
  bu durumu görünce telefon toplamasını başlatır, geriye uyumlu) ve sunucu toplayıcıları arka planda AYNI ANDA çalışır.
  Çalışma `done` için hem sunucu toplaması hem telefon (phone-done ya da zaman aşımı) bitmiş olmalı.
- Sunucu toplayıcıları birbirine paralel, kaynak başına süre bütçesi (varsayılan 90 sn; aşılırsa o kaynağın o ana
  kadarki ilanları alınır, not düşülür). Başvuru adresi çözümü en çok 4 eşzamanlı, kaynak/host başına nazik.
- Değerlendirme boru hattı: sunucu toplamasının ilanları gelir gelmez Claude değerlendirmeye başlar (telefonu beklemez);
  telefonun ilanları ingest edildikçe kuyruğa eklenir. Toplu değerlendirme (5'li) en çok 2 eşzamanlı çağrı.
  ProviderLimited ve Durdur aynen.
- `GET /api/search/runs/latest` ek alan `progress: {server: {state, detail}, phone: {state, detail, sites: {linkedin:
  {done, total}, indeed: {...}}}, ai: {done, total}}` (state: pending|running|done|skipped). Ek uç
  `POST /api/search/runs/{id}/phone-progress {site, done, total}`: kaydeder ve telefon zamanlayıcısını tazeler.
- Mobil ilerleme satırı veriyle: "Kariyer.net taranıyor · LinkedIn 4/12 · Claude 15/72". Anlatıcı cümle yok.
- Telefon: LinkedIn ve Indeed aynı anda (ayrı gizli sayfalar), her adreste phone-progress; LinkedIn ayrıntısı yalnız
  bilinmeyen ilanlar için, en çok 20; bekleme aralıkları insan hızında ama gereksiz uzun değil.

## Emülatör yasak (2026-12-10 08:45)

Kullanıcı kararı: Android emülatörü, adb ile cihaz denemesi ve emülatörde test YASAK. Çalışanlar ve koordinatör
emülatör açmaz. Doğrulama birim/uçtan uca testler ve Expo web duman testiyle yapılır; cihaz denemesini kullanıcı
kendi telefonunda yapar.

## Süreç yasağı (2026-12-10 08:55, 10:22'de kullanıcı kaldırdı)

KALDIRILDI: testler ve derleme yeniden serbest (emülatör yasağı sürüyor). Eski metin: HİÇBİR SÜREÇ ÇALIŞTIRILMAZ. Test (pytest, jest, vitest, e2e, smoke),
tip denetimi (tsc), derleme (npm run build, gradle, expo), paket yöneticisi (npm, uv), sunucu, emülatör, git yazma
yok. Yalnız dosya okunur ve saf kod yazılır. Testler yazılır ama çalıştırılmaz. Raporda "çalıştırılmadı" yazılır.

## Toplu başvuru (2026-12-10 08:55)

Kullanıcı: "Tek tuşla kendi standartlarıma uyan bütün ilanlara başvurmak istiyorum. Asistan 'bu ilanlara başvurmanı
öneriyor' desin, Başvur'a basayım, tak tak hepsine başvursun; benden bir şey beklerse o sayfayı açsın, doldurayım,
devam etsin."

Sözleşme:
- `GET /api/apply/batch/suggested` -> `{items: [{job_id, title, company, score, reason, apply_url, site}],
  skipped: [{job_id, reason}]}`: kararı `apply` olan, açık (skipped/applied değil), başvuru adresi olan, aynı firmaya
  daha önce başvurulmamış ilanlar, puan azalan, en çok 20. Atlananlar nedeniyle (aynı firma, adres yok, giriş
  isteyen site vb.).
- `POST /api/apply/batches {job_ids}` -> `{id, items}`: kullanıcının toplu onayı; kayıt (kim, ne zaman, hangi ilanlar).
  Kullanıcı başına tek açık parti (409). Her ilan için CV ve ön yazı paketi en çok 2 eşzamanlı üretilmeye başlar
  (mevcut start_packet; ProviderLimited olursa kalanlar `needs_user` değil `waiting_ai` kalır ve mesaj).
- `GET /api/apply/batches/current` -> `{id, created_at, status: running|paused|done|cancelled, auto_submit, items:
  [{job_id, title, company, state, reason, packet_status, updated_at}]}`. state: queued | preparing | ready | filling |
  needs_user | submitted | skipped | failed | waiting_ai.
- `POST /api/apply/batches/{id}/items/{job_id} {state, reason?}` (telefonun bildirdiği geçişler; geçersiz geçiş 400),
  `POST /api/apply/batches/{id}/cancel`. Gönderim kaydı mevcut `POST /api/applications/observed` ile.
- Ayar `batch_auto_submit` (kullanıcı başına, varsayılan false). Kapalıyken her ilanda form doldurulur ve kullanıcı
  Gönder'e kendisi basar; motor submit_observed ile bir sonrakine geçer. Açıkken: yalnız form TAMAM ise motor
  gönderir (aşağıdaki koşullar), değilse `needs_user`.
- Motorun kendisi gönderebilmesi için hepsi şart: parti onayı geçerli (parti açık, ilan partide, onaydan sonra 24
  saat geçmemiş), zorunlu alanların hepsi dolu, cevapsız zorunlu soru yok, zorunlu dosya alanı CV ile dolu, görünür
  captcha/doğrulama yok, giriş duvarı yok, şifre ya da TC isteyen zorunlu alan yok, işaretlenmemiş zorunlu onay
  (KVKK, şartlar) kutusu yok. Gönderim yalnız safe.ts'teki tek fonksiyonda (easy_apply_submit gibi: tek kullanım,
  sayfa karması, onaydan sonra değişiklik yok). Pazarlama kutuları kapalı kalır. LinkedIn yalnız Easy Apply.
- needs_user: uygulama içi tarayıcı o ilanda açık kalır, üstte tek satır veri ("Ülke · KVKK onayı"), altta "Sonraki"
  ve "Atla". Kullanıcı Gönder'e basınca (submit_observed) otomatik sonrakine geçer.
- Bugün: önerilen ilan varsa kart "Claude 6 ilana başvurmanı öneriyor" (sağlayıcı adı useAiName), liste
  işaretlenebilir, birincil düğme "6 ilana başvur". Parti sürerken ilerleme "2/6 · GitLab · Dolduruluyor".
- Aynı firmaya ikinci başvuru, tekrarlı başvuru ve kural 2 (şifre/TC/onay kutusu) her yolda geçerli.

## Temizlik (2026-12-10 13:25)

Kullanıcı kararı: (1) Onay kuyruğu ve "İK'ya yaz" KALIR. (2) Teknokent firmaları EKRANI kalkar; firmalar verisi,
eski başvuru kayıtları ve aynı firma kontrolü, MCP şirket arama aracı ve outreach'in firma e-postası kullanımı KALIR.
(3) Kaynaklar ekranı Platformlar ile BİRLEŞİR (kaynak aç/kapa ve Gmail alarm önerileri Platformlar'a taşınır,
/kaynaklar rotası Platformlar'a yönlendirir). (4) Kaldırılmış özelliklerin kalıntıları SİLİNİR: 410 dönen eski uçlar,
hiçbir yerden çağrılmayan modüller, uygulanmış tek seferlik betikler, kullanılmayan mobil bileşen/şema/api
fonksiyonları. Claude bağlayıcısı, kayıtlı cevaplar, gelen kutusu takibi, Easy Apply KALIR. Silme grep ile
"hiçbir yerden çağrılmıyor" kanıtıyla yapılır; şüpheli olan silinmez, rapora yazılır. Kullanıcı verisi (DB tabloları,
dosyalar) silinmez.

## Toplu başvuruda Claude kullanımı (2026-12-10 14:05)

Kullanıcı 13 ilanlık partiyi "tokenimi yemesin" diye 14 sn sonra durdurdu: parti başlar başlamaz bütün ilanlar için
CV + ön yazı (kalite görevleri, en güçlü model, yüksek düşünme) en çok 2 eşzamanlı üretilmeye başlıyordu.
Sözleşme:
- Paket üretimi tembel: yalnız sıradaki ilan ve ondan sonraki bir ilan hazırlanır (ileri bakış 1). Kullanıcı durdurursa
  boşa üretim en çok 2 ilan.
- Partide ön yazı peşin üretilmez. Formda ön yazı alanı yoksa ya da isteğe bağlıysa hiç üretilmez. Zorunlu ön yazı
  alanı varsa öğe needs_user olur, engel "Ön yazı" ve tek dokunuşla "Ön yazı yaz" (o ilan için yalnız cover_letter
  görevi), bitince form yeniden doldurulur. Tekil Başvur akışı (parti dışı) bugünkü gibi kalır.
- Parti kartında başlamadan önce tek satır veri: "13 ilan · 13 CV" (ön yazı sayılmaz).

## Teknokent kampanyası uygulamada (2026-12-11 09:50)

Kullanıcı: "uv ile başlayan python komutları yerine uygulamayı kullanmak istiyorum." Bugün kampanya yalnız betiklerle:
`scripts/import_park.py` (liste sayfasından firma çekme), `guess_websites.py`, `find_emails.py` (app/scraping/
contact_finder), `send_batch.py prepare|send` (şablonlu e-posta + CV eki, outbox JSON, 60-120 sn arayla, --limit),
`log_reply.py` (cevap/geri dönüş kaydı). Site tanımları `backend/app/scraping/sites/*.yaml`. Firmalar ortak
(shared.db companies), kimin kime yazdığı kullanıcı başına (e-posta geçmişi, applications). Bunların hepsi uygulamaya
taşınır; betikler kalır ama artık gerekmez.

Sözleşme (backend):
- `GET /api/campaign/parks` -> `[{slug, name, city, firms, with_email, emailed, replied, bounced, last_scan_at}]`
  (emailed/replied/bounced o kullanıcıya göre).
- `POST /api/campaign/parks/{slug}/scan` -> arka plan işi: liste sayfası, site tahmini, e-posta bulma; tek seferde tek
  tarama (tarayıcı kilidi); `GET /api/campaign/jobs/current` -> `{id, kind, slug, state, done, total, detail, error}`;
  Durdur `POST /api/campaign/jobs/current/cancel`.
- `POST /api/campaign/parks {name, city, list_url, detail_pattern?, dry_run: true}` -> önizleme `{found, sample:[...]}`;
  `dry_run: false` kaydeder (yaml ya da DB'de park tanımı; oluşturan kullanıcı kaydedilir).
- `POST /api/campaign/prepare {slugs, limit}` -> kullanıcının e-posta taslakları mevcut Onay kuyruğuna (outreach_queue,
  type email, `campaign: true`). Süzgeçler kullanıcı ayarından, koda gömülü değer YOK: `campaign_settings {cities_office:
  [..], allow_remote: bool, sector_filter: bool, extra_keywords: [..]}` (GET/PUT /api/settings; varsayılan şehirler arama
  planındaki ofis yerleri, anahtar kelimeler plan + Hayat Belgesi becerileri). Elenen nedenler sayılır: geçerli adres yok,
  daha önce yazıldı, aynı firmaya başvuruldu, şüpheli adres, şehir dışı, ilgisiz sektör, geri dönmüş adres. Yanıt
  `{prepared, skipped: {neden: sayı}}`.
- Taslak metni bugünkü şablon (yapay zekasız, Hayat Belgesi ve Başvuran bilgilerinden), CV eki kullanıcının ana CV'si.
  Claude sınırdayken de çalışır. Anlatıcı/AI kokan dil yok, parantez içi açıklama yok.
- Gönderim mevcut onay + sınırlı gönderici: günlük `daily_email_limit`, gönderimler arası rastgele 60-120 sn.
- Gelen kutusu (IMAP, mevcut): cevap ve geri dönüş kampanya mailleriyle eşleşir; geri dönen adres "geçersiz" işaretlenir ve
  bir daha önerilmez; cevaplar Başvurularım'da aşamayı günceller (log_reply'in yaptığı).
Mobil: Ben > "Teknokent kampanyası": park listesi ve sayılar, Tara + ilerleme + Durdur, "Teknokent ekle" (ad, şehir, liste
adresi, önizleme, kaydet), parklar seçilip "N taslak hazırla" -> Onay kuyruğu (kampanya süzgeci), kampanya ayarları.

## Kampanya e-postaları yapay zekayla, bağımsız incelemeyle (2026-12-11 10:05)

Kullanıcı: "Bir yapay zeka sağlayıcısı aktifse ve 429 dönmüyorsa şablon kullanılmasın. Değilse kullanıcıya sorulsun:
şablonla gönderelim mi, şablon bu. Sonra her taslağı yapay zeka ayrı, bağımsız bir bağlam ve istemle incelesin.
Amaç kolaylaştırmak ve otomasyon; kullanan kişinin işi zorlaşmasın."

Sözleşme (önceki kampanya bölümünü günceller):
- `POST /api/campaign/prepare {slugs, limit, use_template?: bool}`:
  - Sağlayıcı kullanılabilirse (atanmış, `limited_until` yok): arka plan işi başlar, `{job_id, mode: "ai", candidates: N,
    calls_estimate: 2N}`. Her firma için AYRI çağrı (görev `outreach`): firma bilgisi (ad, park, şehir, faaliyet alanı,
    varsa site metninden kısa özet) + Hayat Belgesi + Başvuran bilgileri + Arama Profili; çıktı {subject, body};
    finalize_text (grounding + anti-slop). Ardından AYRI, BAĞIMSIZ inceleme çağrısı (görev `validate`, önceki çağrının
    bağlamı yok, yalnız taslak + firma bilgisi + Hayat Belgesi): işe alan kişinin gözüyle değerlendirir; kurallar: yalnız
    Hayat Belgesindeki gerçekler, firma adı doğru, kalıp/yapay zeka kokan ifade yok, parantez içi açıklama yok, büyük harf
    abartısı yok, kısa ve kişisel; çıktı {ok, issues: [..], subject?, body?}. Düzeltme gelirse bir kez uygulanır ve yeniden
    finalize_text. Taslak kuyruğa `review: {ok, issues, revised: bool}` ile düşer. En çok 2 eşzamanlı çağrı, ilerleme
    `GET /api/campaign/jobs/current` (kind "draft", done/total, detail "Claude yazıyor" / "İnceleniyor"), Durdur.
  - Sağlayıcı yok ya da sınırda ya da ilk çağrı 429: 200 `{mode: "needs_template_consent", reason: "<Türkçe neden, sınırın
    açılacağı zaman>", template: {subject, body}}` (body bir örnek firma için doldurulmuş hali), hiçbir taslak yazılmaz.
  - `use_template: true`: şablonla taslaklar (yapay zekasız), `review: null`, kuyrukta "Şablon" işaretli.
  - İş ortasında sınır gelirse: yazılanlar kalır, iş `limited` biter, `{done, remaining, reason}`; kalan için yine
    şablon onayı sorulabilir.
- Mobil: "N taslak hazırla" öncesi tek satır "38 firma · Claude yazar ve inceler" (sağlayıcı adı useAiName). Şablon onayı
  penceresi: neden satırı, şablonun konu ve gövdesi, "Şablonla hazırla" / "Vazgeç". İlerleme "Claude 12/38". Kuyrukta
  kampanya taslağında küçük durum: "İncelendi", "İncelendi · 2 düzeltme" ya da "Şablon".

## Yazım kalitesi: örnekli istem, yapay zeka kokusu sıfır (2026-12-11 10:06)

Kullanıcı: "Maillerin özellikle AI slop olmaması gerekiyor. Gerekirse internetten cover letter ve mail örnekleri
bulalım, bunları prompta örnek olarak gömelim."

- Web metinleri istemlere ve repoya kopyalanmaz (telif, repo herkese açık, model örneği kopyalar). Bunun yerine
  internetteki işe alımcı rehberlerinden çıkarılan ilkelerle ÖZGÜN örnekler yazılır: sahte kişi Deniz Yılmaz, uydurma
  firmalar. Kaynak URL'leri yalnız modül yorumunda listelenir.
- Yeni modül `backend/app/ai/style/fewshot.py`: görev başına (outreach, cover_letter, answers) ve dil başına (tr, en)
  2-3 iyi örnek + 1 kötü örnek ve neden kötü olduğu. `examples_block(task, lang) -> str` ve
  `reviewer_rubric(lang) -> str` dışa açılır. `router.build_system` WRITING_TASKS için bloğu ekler; başında "Bu örnekler
  başka bir kişiye ait. Olgularını, firma adlarını, cümlelerini kullanma. Yalnız uzunluk, ton ve yapıyı al." yazar.
- İlkeler: outreach 60-120 kelime, konu satırı firma + rol + en güçlü gerçek olgu; ilk cümle doğrudan kim olduğun ve ne
  istediğin; tek somut kanıt (proje, sayı, teknoloji, bağlantı); firmaya dair tek somut ve doğru bağ (yalnız verilen firma
  bilgisinden); küçük ve net bir istek; kapanış bir satır. Ön yazı 150-250 kelime, aynı ilkeler, ilandaki 1-2 gereksinimi
  Hayat Belgesindeki olguyla eşleştir. Cümle uzunluğu değişken, tek tip coşku yok, iltifat yok.
- `checker.py` yasaklı listeleri araştırmadan gelen kalıplarla genişler (ör. "I hope this email finds you well",
  "I came across", "eager to contribute", "valuable asset", "throughout my career", "what drew me"; Türkçe karşılıkları
  "umarım iyisinizdir", "karşıma çıktı", "bünyenizde", "aramıza katılmak", "uzun süredir takip ediyorum", "vizyonunuz",
  "misyonunuz", "başarınıza katkı"). Few-shot örneklerle 6 kelimelik örtüşme ve örneklere özgü olguların (uydurma firma
  ve proje adları) çıktıda görünmesi sorun sayılır.
- İnceleme çağrısı (`validate`, kampanya) `reviewer_rubric(lang)` kullanır: işe alan kişi gözüyle 30 saniyede okur,
  yapay zeka kokan her cümleyi ve gerekçesini listeler, düzeltilmiş metni verir.
- `backend/scripts/eval_writing.py`: sahte Hayat Belgesi (Deniz Yılmaz) ve 3 uydurma firma ile gerçek sağlayıcıdan
  taslak üretir, denetim sonuçlarıyla yazdırır. Testlerde gerçek sağlayıcı yok.

## Tek APK, bildirim yakalamalı (2026-12-11 10:50)

Kullanıcı: "Tek bir sürümümüz olsun, bildirimli ve bildirimsiz değil."

Karar: tek APK, NotificationListenerService HER ZAMAN içinde (kullanıcı bildirim yakalamayı istiyor, uygulama izni kendisi
ister). Bedeli: ilk kurulumda Play Protect taramasını bir kez duraklatmak; README ve indirme sayfası bunu tek yerde anlatır.
- Mobil: `TPH_NOTIFY_LISTENER` bayrağı ve `extra.notifyListener` kalkar; `modules/tph-notify/app.plugin.js` app.config.ts'de
  her zaman listede. `notifyCaptureEnabled()` kalkar ya da her zaman true; Ayarlar'daki "Bildirimleri yakala" bölümü her
  zaman görünür. Güncelleme kontrolü `?variant=` göndermez; varyant mantığı ve "Bu sürüm bildirimleri yakalar..." satırı
  kalkar, güncelleme kartı yalnız sürüm ve notları gösterir. Sürüm 1.5.0 (versionCode 16).
- Sunucu: `/api/app/version` tek kayıt döner `{version, apk_url, notes, published_at}`. Eski istemciler için uyum: yanıtta
  `apk_url_notify` = apk_url, `variant: "notify"` ve `notify: {version, apk_url, notes}` aynı değerlerle kalır (eski
  standart sürüm bu sayede Play Protect satırını gösterir, eski bildirimli sürüm aynı APK'yı alır). `?variant=` yok sayılır.
  `app_variant` ayarı artık etkisiz: PUT'ta kabul edilir ama kullanılmaz (400 vermez), GET'te dönmez. latest.json'da
  `notify` bloğu yazılmaz; okurken varsa yok sayılır.
- `deploy/publish_apk.sh <apk> <ver> "<notlar>"`: tek APK; `techparkhunter-<ver>.apk`, `techparkhunter.apk` ve eski
  bağlantılar için `bildirimli.apk` sembolik bağlantısı aynı dosyaya; son 3 sürüm kalır; `--notify-only` ve 4. argüman
  kalkar (verilirse anlaşılır hata). Eski `bildirimli-*.apk` dosyalarını silmez.
- İndirme sayfası ve README: tek indirme bağlantısı, Play Protect'i bir kez duraklat, kur, yeniden aç; bildirim izni için
  kısıtlı ayarlar rehberi. "Bildirimli sürüm" sözü hiçbir kullanıcı metninde kalmaz.
- Derleme makineyi yormasın: koordinatör derlemeyi `nice -n 19 ionice -c3` ve `--max-workers=2` ile, tek sefer yapar.

## Teknokent kampanyası: seçilenleri toplu tara (2026-12-11 15:05)

Kullanıcı: "Teknokent kampanyasında neden toplu tarama yok, seçtiklerimi toplu tarayayım."

- Sunucu: `POST /api/campaign/scan {slugs: [..]}` 202. Tek iş (kind "scan") parkları SIRAYLA tarar; mevcut tek tarama
  kilidi aynen (başka tarama sürüyorsa 409, Türkçe neden). Bilinmeyen slug 404, boş liste 400, en çok 30 park, yinelenen
  slug tekilleşir. `GET /api/campaign/jobs/current` ek alanlar: `parks_total`, `parks_done`, `current_park {slug, name}`,
  mevcut `done/total` o parkın firma ilerlemesi; `results: [{slug, name, found, new, with_email, error?}]` her park
  bitince eklenir. Bir parkın hatası işi durdurmaz, o parkın sonucuna `error` yazılır, sıradakine geçilir. Durdur tüm işi
  durdurur; biten parkların verisi ve `mark_scanned` kalır, iş `cancelled` biter. `POST /parks/{slug}/scan` uyum için
  kalır ve `slugs: [slug]` ile aynı yolu kullanır. Kişiye özel değer yok; her kullanıcı kendi firmalarına yazar.
- Mobil (Campaign.tsx): park satırlarındaki seçim kutuları zaten var. Seçim varken alt çubukta "N parkı tara" düğmesi
  ("N taslak hazırla"nın yanında). Çalışırken tek satır: "2/5 · Teknopark İzmir · 34/96" + çubuk + Durdur; satır başına
  "Tara" düğmesi kalır ama tarama sürerken pasif. Bitince özet: "5 park tarandı · 120 yeni firma · 38 e-postalı", hata
  varsa "1 park taranamadı" dokununca park adı ve hata. Sonra seçim kalır ki aynı seçimle taslak hazırlanabilsin.

## Görünüm: varsayılan koyu, her yerde (2026-12-11 15:55)

Kullanıcı: "Tarayıcıda çalışanın renklerini değiştirmemişsiniz." Neden: tema sistem ayarını izliyor (`useColorScheme`),
masaüstü tarayıcı açık modda olduğu için web açık paletle açılıyor, telefon koyu.
- Mobil ve web: varsayılan KOYU. Ben > Ayarlar'da "Görünüm" tek satır seçici: Koyu / Açık / Sistem. Seçim cihazda
  saklanır (AsyncStorage, web'de localStorage üzerinden aynı API), sunucuya gitmez. `ThemeProvider` bu tercihi okur,
  "Sistem" seçiliyse `useColorScheme`. İlk karede beyaz parlama olmasın: `mobile/public/index.html` gövde arka planı
  ve `theme-color` koyu zemin (`dark.bg`); Android `userInterfaceStyle` koyu varsayılanla uyumlu.
- Eklenti (`extension/src/ui/theme.ts`): koyu varsayılan, açık palet yalnız `prefers-color-scheme: light` iken değil,
  eklentide ayar yoksa her zaman koyu. Eklenti ayar ekranı varsa aynı üç seçenek, yoksa yalnız koyu.
- Testler: varsayılan koyu, tercih kaydı ve okunması, Sistem modunda sistem şemasını izleme.

## Açık mor tema ve ilan kartı yenilemesi (2026-12-11 16:00)

Kullanıcı bir Pinterest iş ilanı uygulaması tasarımını gösterdi (beyaz zemin, lavanta yüzeyler, çivit/mor vurgu, firma
logolu kartlar, maaş satırı, çalışma şekli çipleri, arama kutusu + konum çipleri, detayda beceri çipleri ve altta tek büyük
"Başvur"). Kararı: "Yap. Mor ve açık temayı ben sevmiştim." Bu bölüm önceki "varsayılan koyu" bölümünün varsayılanını
DEĞİŞTİRİR.
- Tema: `tokens.ts` açık paleti çivit/mor: zemin çok açık lavanta, yüzey beyaz, metin koyu lacivert, birincil çivit
  (örnek #4F46E5 civarı, beyaz metinle AA kontrast), birincil yumuşak lavanta, çipler için yumuşak çivit/pembe/yeşil.
  Koyu palette birincil de aynı ailede (açık çivit/lavanta). Puan bantları ve aşama renkleri anlamını korur, kontrast AA.
  Varsayılan tercih "Açık"; Koyu ve Sistem Ayarlar'da kalır. `public/index.html` ve app.config arka planı açık zemin.
  Eklenti aynı açık paleti varsayılan kullanır. Köşe yüzeyde 14-16, kartlar yumuşak gölge ya da ince kenar. Yazı IBM Plex
  kalır. `docs/design/2026-12-arayuz.md` güncellenir.
- Alınanlar: (1) her ilan kartında firma logosu, yoksa firma adının baş harfli renkli kutusu; (2) maaş biliniyorsa vurgulu
  satır; çipler: çalışma şekli (Uzaktan/Hibrit/Ofis), tür (Staj/Tam zamanlı/Yarı zamanlı, biliniyorsa); (3) Bugün'ün
  üstünde arama kutusu (başlık, firma, konum içinde yerel süzme) ve çipler: Tümü + kullanıcının Arama Profili/planındaki
  şehirler + Uzaktan (şehirler GÖMÜLMEZ, kullanıcının verisinden gelir); (4) ilan detayında beceri çipleri: eşleşenler
  vurgulu, eksikler sönük (ats/ai_eval verisinden), altta sabit tek büyük "Başvur" düğmesi, onun altında ilana git
  bağlantısı.
- Alınmayanlar: bina/stok fotoğrafı, selam emojisi, yüzen istatistik kutuları, büyük boş alan. Ekrana sığan ilan sayısı
  belirgin düşmesin.
- Logo (sunucu): `GET /api/logo?domain=<alan adı>` kimlik doğrulamalı; sunucu yalnız o alan adının kendi sitesinden
  favicon/apple-touch-icon/`<link rel=icon>` çeker (üçüncü taraf logo servisi YOK, kullanıcının baktığı firmalar dışarı
  sızmaz), görsel türü ve 200 KB sınırı, özel/yerel IP'lere istek yok (SSRF), 5 sn zaman aşımı, sonuç `DATA_DIR/logos/`
  altında 30 gün önbellek (olumsuz sonuç da 1 gün), yanıtta uzun Cache-Control. İlan yanıtına `company_domain` alanı:
  bilinen firma sitesinden (apply_url firmanın kendi alanıysa, kampanya firma kaydı, Kariyer.net firma sitesi); iş
  sitesi alanları (linkedin, indeed, kariyer.net, greenhouse, lever, ashby, workable, remoteok, weworkremotely ve benzeri)
  firma alanı sayılmaz, o zaman null ve mobil baş harf gösterir.

## Yazım kalitesi: gerçek Claude denemesinden düzeltmeler (2026-12-14 09:45)

`scripts/eval_writing.py` gerçek Claude ile çalıştı (sahte profil). Kampanya e-postaları temiz: kalıp yok, somut olgu,
60-100 kelime, konu satırı iyi; bağımsız inceleme gerçek sorunları yakaladı (tekrar, yanlış zaman kipi) ve düzeltti.
Bulunan sorunlar ve kararlar:
- İmza tekrarı: kampanya taslaklarında "deniz@example.com" iki kez, bazılarında ad yok. Kural: model imza/iletişim satırı
  YAZMAZ (istemde söylenir); kod gövde sonundaki ad/e-posta/telefon satırlarını temizler ve Başvuran bilgilerinden tek
  standart imza ekler (ad, e-posta; telefon yalnız kullanıcı girdiyse). Ön yazı ve kampanya için aynı yardımcı.
- Tekrarlanan cümle: aynı olgu iki paragrafta. Kod düzeyinde yakın-yinelenen cümle ayıklama (fold + kelime kümesi
  benzerliği en az 0,8 olan ikinci cümle düşer), finalize_text sonunda, her yazım görevinde.
- Ön yazı ve form cevapları zayıf: grounding 10 cümle çıkarınca metin kesik kesik kalıyor; "Eksiklerim de var" gibi
  içi boş cümle few-shot yapısından kopyalanmış; cevap soruyu yanıtlamıyor. Kararlar: (1) finalize_text en az 3 cümle
  çıkardıysa ya da metin hedef uzunluğun yarısının altına düştüyse bir kez yeniden yazdırır (kalan olgularla, yeni olgu
  yok) ve yeniden denetler; (2) few-shot ve istem: "eksik yönden söz edeceksen somut adını ver, yoksa hiç yazma";
  cevaplarda ilk cümle soruyu doğrudan yanıtlar; firma bağı yalnız verilen firma bilgisinde somut bir dayanak varsa,
  yoksa o cümle yazılmaz; (3) ön yazıya da kampanyadaki bağımsız inceleme (`reviewer_rubric`, ön yazı ölçütleriyle:
  150-250 kelime, ilandaki 1-2 gereksinim olguyla eşleşmiş) uygulanır; ön yazı yalnız istek üzerine üretildiği için
  maliyeti kabul edilebilir. Form cevaplarına ek çağrı YOK (toplu başvuruda maliyet), yalnız kod denetimleri.
- İngilizce kampanya gövdesi kim olduğunu ve ne istediğini söylemeden başlıyor: istem ve inceleme ölçütü ilk cümlede
  kim olduğunu ve hangi rolü istediğini ister (TR ve EN).

## Claude harcaması yasak (2026-12-14 09:45)

Kullanıcı: "Claude tokenimden harcama sakın!" Kullanıcının hesabındaki yapay zeka sağlayıcısı (Claude CLI/API ya da
başka) koordinatör ve çalışanlar tarafından HİÇ çağrılmaz: deneme betikleri (`scripts/eval_writing.py` dahil), duman
testleri, sunucuda elle çalıştırılan kod. Yalnız kullanıcının kendisi uygulamada bir düğmeye basınca harcanır. Gerçek
çıktı gerekirse kullanıcıdan açık onay alınır, onay yoksa sahte sağlayıcıyla test edilir.

Ek (2026-12-14 09:52): "Yazım kalitesi: gerçek Claude denemesinden düzeltmeler" bölümündeki madde (3) DEĞİŞTİ: ön yazıya
bağımsız inceleme çağrısı EKLENMEZ (kullanıcı Claude harcamasına duyarlı, toplu başvuruda ön yazı da üretilebiliyor).
Ön yazı ve form cevapları için yalnız kod denetimleri ve koşullu tek yeniden yazım (3+ cümle düştüyse) kalır. Bağımsız
inceleme yalnız kampanya e-postalarında, kullanıcının istediği gibi. Kodlama çalışanları başka bir hesapta çalışır;
yasak yalnız kullanıcının uygulamadaki sağlayıcısı içindir.

## Uygulama içi asistan (2026-12-14 10:20)

Kullanıcı Claude Desktop'ta yaptığı sohbeti uygulamada istiyor: "bu ilana başvurayım mı", "bu soruya ne yazayım",
"dönen maillere bak". Kullanıcının kendi sağlayıcısıyla, yalnız kullanıcı mesaj gönderince çağrı (mesaj başına tek çağrı).
- Görev: `TASKS`'a `assistant` eklenir; yönlendirme ekranında atanabilir, atanmamışsa `evaluate`'in sağlayıcısı kullanılır.
  WRITING_TASKS'a girmez ama yazım kuralları (style_rules) sistem metnine eklenir; Hayat Belgesi ilgili parçaları
  (KNOWLEDGE) ve Arama Profili girer. ProviderLimited ve sağlayıcı yok durumları mevcut 409 biçimiyle döner.
- Bağlam (sunucu kurar, kısa tutar): seçili ilan varsa başlık, firma, konum, açıklamanın ilk 3000 karakteri, fit puanı
  ve gerekçesi; son 15 başvuru (firma, rol, aşama, tarih); son 10 gelen cevap ya da geri dönüş (firma, konu, ilk 300
  karakter, tarih; e-posta adresleri maskelenir); arama planı özeti. Parolalar, TC, sırlar, çerezler ASLA girmez.
- Uçlar: `POST /api/assistant/messages {thread_id?, job_id?, text}` -> `{thread_id, message: {id, role, text,
  created_at}}`; `GET /api/assistant/threads` (son 30, başlık ilk kullanıcı mesajından 60 karakter, job_id, updated_at);
  `GET /api/assistant/threads/{id}`; `DELETE /api/assistant/threads/{id}`. Konuşma geçmişinden son 12 mesaj gönderilir.
  Kullanıcı başına tph.db tabloları `assistant_threads`, `assistant_messages`. Metin en çok 4000 karakter (400).
- Sistem istemi: Türkçe cevap (kullanıcı başka dilde yazarsa o dil), kısa ve somut, yalnız verilen bağlamdaki olgular,
  bilmediğini söyler; başvuru ya da e-posta GÖNDERMEZ, gönderilecek metin isterse taslak verir; "başvurayım mı"
  sorusunda evet/hayır/belki ile başlar ve 2-3 gerekçe; form sorusu cevaplarında Hayat Belgesi dışı olgu yok.
- Mobil: Ben altında "Asistan" satırı ve ilan detayında küçük "Asistana sor" düğmesi (ilanı bağlam olarak bağlar,
  üstte ilan çipi). Ekran: sohbet listesi, giriş kutusu, Gönder, yazıyor göstergesi, asistan mesajında Kopyala.
  Üstte "Yeni sohbet" ve geçmiş sohbetler listesi (sil). Sınır doluysa sunucunun Türkçe nedeni tek satır. Boş
  ekranda 3 öneri çipi: "Bu ilana başvurayım mı?" (ilan bağlıysa), "Gelen cevaplara bak", "Bu hafta neye odaklanayım?".
  Açık mor tema, sade, emoji yok.
- Testler sahte sağlayıcıyla; gerçek sağlayıcı ÇAĞRILMAZ (bkz. "Claude harcaması yasak").

## Yeni junior kaynakları (2026-12-14 11:10)

Kullanıcı "yap, sorma" dedi; junior/staj/yeni mezun ilanları için yeni Türkçe kaynaklar eklenir: techcareer.net,
toptalent.co (staj ve yeni mezun listeleri), anbeankampus.co (ilanlar). Youthall toplayıcısının kalıbıyla
(`app/jobs/collectors/youthall.py`: liste + detay, JSON-LD varsa `apply_ld`, `run_browser_source` ya da düz HTTP).
- robots.txt'e uy; izin yoksa o kaynak eklenmez ve rapor edilir. İstek hızı düşük (kaynak başına sayfa arası en az 2 sn),
  kaynak bütçesi mevcut SOURCE_BUDGET ile.
- Kaynak listesine `enabled: False` ile eklenir (diğer tarayıcı kaynakları gibi); Platformlar ekranında açılıp kapanır.
  Arama planı önerisi (`/api/search-plan/suggest`) kullanıcının seviyeleri staj/yeni mezun/junior ise bu kaynakları
  önerilenler arasında sayar. Şehir/seviye kodda gömülü değil, plandan gelir.
- Başvuru türü: site içi başvuruysa sitenin başvuru adresi, firmanın kendi formuna gidiyorsa o adres (apply_resolve
  zaten varsa ona bırakılır). İlanın firma alanı `company_domain` kuralına uyar (iş sitesi alanları hariç).
- Test fikstürleri: her siteden en çok 3 ilanlık kırpılmış HTML, kişisel e-posta ve telefon ayıklanmış; testler ağa
  çıkmaz. Fikstür üretmek için her siteye en çok birkaç istek.

## Asistan balonu (2026-12-14 11:18)

Kullanıcı: "Asistan ufak daire şeklinde ekranın bir yerinde dursun, sürükleyerek istediğim yere taşıyabileyim;
tıklayınca asistan sayfasına atabilir ya da doğrudan orada konuşabilirim, sen seç." Seçim: dokununca OLDUĞU YERDE
alt sayfa (yarım ekran) açılır, konuşma orada; köşedeki "Tam ekran" simgesi /asistan sayfasına aynı sohbetle geçer.
- Balon: 52 px daire, birincil çivit zemin, beyaz sohbet simgesi (ışıltı/yıldız simgesi YOK), yumuşak gölge. Kök
  düzende tek sefer, tüm ekranların üstünde. Sürüklenir (gesture-handler + reanimated, web'de fare ile de); bırakınca
  en yakın yan kenara yapışır, güvenli alan ve alt sekme çubuğunun içine girmez. Dokunma ile sürükleme ayrımı 6 px
  eşiği. Konum cihazda saklanır (lib/storage), ilk konum sağ alt, sekme çubuğunun üstü.
- Gizlendiği yerler: giriş/kayıt, /asistan sayfasının kendisi, uygulama içi tarayıcı (form alanlarını örtmesin, motorla
  çakışmasın), klavye açıkken. Ayarlar'da "Asistan balonu" aç/kapa (varsayılan açık, cihazda saklanır); kapalıyken
  Ben > Asistan satırı kalır.
- Alt sayfa: mevcut Assistant bileşeninin sohbet kısmı yeniden kullanılır (kod tekrarı yok). Açık ilan detayı
  ekranındaysa o ilan otomatik bağlanır (üstte kaldırılabilir ilan çipi, job_id gönderilir). Son sohbet devam eder,
  "Yeni sohbet" var. Aşağı çekince ya da arka plana dokununca kapanır. İlan detayındaki ayrı "Asistana sor" düğmesi
  kalkar (balon onun işini görür).
- Sürüm 1.5.4 / versionCode 20. Erişilebilirlik: balon etiketi "Asistan", rol button. Testler: dokunma alt sayfayı
  açar, sürükleme açmaz ve konumu kaydeder, kenara yapışma hesabı, gizlenme koşulları, ilan otomatik bağlama, ayar kapalıyken
  balon yok.

## Site profilleri: LinkedIn, Indeed, Kariyer.net (2026-12-14 11:20)

Amaç: kullanıcının bu sitelerdeki profilini Hayat Belgesinden doldurmasını kolaylaştırmak ve CV'yi yüklemek. Kurallar:
olgular yalnız Hayat Belgesinden (uydurma yok), KAYDET/GÖNDER düğmesine motor BASMAZ (kullanıcı basar), parola/TC alanı
yok, pazarlama kutuları boş, yapay zeka çağrısı yalnız kullanıcı "Hazırla"ya basınca (site başına tek çağrı).
- Sunucu: `POST /api/profiles/{site}/prepare` (site: linkedin | indeed | kariyernet) tek çağrı (görev `cv`
  yönlendirmesiyle, yeni görev açılmaz), çıktı site alanlarına göre JSON: linkedin {headline <=220, about <=2600,
  experiences[{title, company, start, end, description <=2000}], education[{school, degree, field, start, end}],
  skills[<=50]}, indeed {headline, summary, experiences, education, skills}, kariyernet {ozet/hakkimda, deneyimler,
  egitim, yetenekler, yabanci_diller}. finalize_text ile grounding ve üslup denetimi; sınırlar kodda kesilir.
  `GET /api/profiles/{site}` son hazırlanan paketi döner (kullanıcı başına saklanır), `DELETE` siler. Sağlayıcı
  sınırı ya da yok: mevcut 409 biçimi. CV dosyası: kullanıcının ana CV'si (mevcut CV üretim/önbellek yolu, yoksa
  "Önce CV oluştur" nedeni).
- Motor: yeni `profileFill(pack, site)` modu. Profil düzenleme sayfalarında görünen alanları etiket/aria/placeholder ile
  eşleştirip doldurur (başlık, özet, beceri girişi), dosya girişine CV'yi ekler; deneyim/eğitim gibi çoklu kayıt
  formlarında yalnız açık olan formu doldurur, yeni kayıt açmak için düğmeye basmaz. Kaydet/Gönder/Save/Submit/
  Paylaş/Post düğmelerine asla dokunmaz (safe.ts denetimi bu modda da geçerli). Doldurduğu ve dolduramadığı
  alanları döner. ENGINE_VERSION yükselir, `npm run build` mobil üretilmiş dosyayı günceller; eklenti de aynı motoru
  kullanır.
- Mobil (asistan balonu işinden SONRA): Ben altında "Site profilleri": site seçimi, "Hazırla" (tek çağrı, maliyet
  satırı), alan alan metinler ve her birinde Kopyala, "Siteyi aç" (uygulama içi tarayıcıda profil düzenleme sayfası,
  açılınca motor profileFill çalışır ve "N alan dolduruldu, kaydetmeyi sen yap" satırı), CV yükleme ipucu.

## Platformlar: yeni sitelerde giriş ve kaybolan bağlı işareti (2026-12-14 13:50)

Kullanıcı: (1) "Techcareer ve diğerlerini koymuşsun ama giriş yapma kısmı yok." (2) "Platformlar sayfasından çık gir
yaptığımda oturumların açık olduğunu gösteren tikler gidiyor, sayfayı yenilemem gerekiyor; yenileyince de 'Yeniden
bağlan' değil 'Bağlan' çıkıyor, yalnız düğme değişiyor."
- (1) `backend/app/live/sites.py` SITES'a techcareer, toptalent, anbeankampus eklenir: gerçek giriş adresleri (siteye
  az sayıda istekle doğrula), oturum denetimi telefonda (probe), sunucuya çerez GÖNDERİLMEZ (bu siteler sunucuda herkese
  açık listeden toplanır; mobil `PHONE_ONLY_SITES` mantığı bunları da kapsar ya da site kaydındaki bir alanla belirlenir,
  liste kodda ikinci kez tekrarlanmaz). Uygulama içi başvuru (site içi EASY_APPLY) bu oturumu kullanır.
- (2) Hata ayıklama önce: ekrana dönüşte `phone-check` sorgusunun neden boş/bilinmiyor döndüğünü bul (gizli sayfa
  hazır olmadan probe, sorgu önbelleğinin ekran ayrılınca düşmesi, hiddenQueue sırası, useFocusEffect yalnız
  live-status'u tazeliyor). Düzeltme ilkeleri: son bilinen telefon sonucu site başına cihazda saklanır ve ekran açılınca
  HEMEN gösterilir (yeniden kontrol arkada sürer, sonuç gelince güncellenir; kontrol başarısızsa son bilinen kalır,
  "son kontrol: saat" satırı); düğme metni bilinen duruma göre: bağlıysa "Yeniden bağlan", değilse "Bağlan"; yenileme
  yalnız metni değil işareti de doğru günceller. Birim testleri: ekrandan çıkıp girince işaret kalır, kontrol hatasında
  son bilinen kalır, düğme metni durumla tutarlı.

## ACİL: Başvur ekranında doldurmama ve tekrarlanan Claude çağrıları (2026-12-14 13:52)

Kullanıcı Başvur'a bastı (ilan wwr_fullstack, başvuru adresi job-boards.greenhouse.io/<firma>/jobs/<id>, yeni Greenhouse
"job-boards" React formu). Sunucu günlüğü: fill-context 200, cv.pdf 200, ilk POST /api/fill/answers 200, sonra
`answers -> Claude` çağrıları 7-10 sn arayla durmadan başlıyor (2 dakikada 8), yanıt satırı yok (eşzamanlı birikiyor).
Form alanları dolmuyor. Bu kullanıcının Claude kotasını yakıyor: en yüksek öncelik.
- Kök neden bulunur (tahmin: React kontrollü input değeri yanlış yöntemle yazılıyor, React yeniden çizince alan boşalıyor,
  motor boş alan görüp yeniden doldurmaya ve yeniden cevap istemeye giriyor; MutationObserver/yeniden tarama döngüsü).
  Gerçek sayfada doğrula: `engine/scripts/e2e.py` kalıbıyla Playwright Chromium, gerçek Greenhouse job-boards ilan
  sayfası (herkese açık), sahte kişi Deniz Yılmaz ve SAHTE cevap sunucusu (gerçek yapay zeka YOK). Hiçbir gönder
  düğmesine basılmaz, form gönderilmez; yalnız alanlar yazılır ve okunur. Sayfaya en az istek.
- Düzeltmeler: (1) motor React kontrollü input/textarea/select/combobox için yerel değer ayarlayıcı + input/change/blur
  olayları, yazdıktan sonra değeri doğrular; (2) motor sayfa başına cevap isteğini tekilleştirir: aynı soru kümesi için
  uçuşta istek varsa yenisini atmaz, bir sayfada en çok 2 cevap isteği, sonuçları önbellekte tutar, yeniden taramada
  aynı soruları yeniden sormaz; (3) sunucu `/api/fill/answers`: kullanıcı + iş + normalize soru kümesi için uçuştaki
  isteği paylaşır, sonucu 30 dk önbellekler, iş başına 10 dakikada en çok 3 yapay zeka çağrısı, aşınca 429 Türkçe neden
  ve çağrı yok. Testler: döngü yeniden üretilir ve düzeltmeyle tek çağrı; sunucu birleştirme/önbellek/sınır.
- ENGINE_VERSION yükselir, `npm run build`, eklenti `npm run zip` (motoru da derler).

## EEO / gönüllü kimlik soruları (2026-12-14 14:13)

Cinsiyet, ırk/etnik köken, gazilik, engellilik, cinsel yönelim, zamir gibi gönüllü kimlik (EEO, "voluntary self
identification") soruları hassas alan sayılır: yapay zekaya SORULMAZ, motor ilk seçeneği ya da tahmin SEÇMEZ. Kullanıcının
kayıtlı cevabı varsa o kullanılır, yoksa alan boş kalır (bu sorular formda isteğe bağlıdır). Sınıflandırma motorda ve
sunucuda aynı kural listesiyle (rules.json / safety), testli.

## Platform oturumu: yalnız olumlu kanıtla "bağlı" (2026-12-14 15:05)

Kullanıcı: Techcareer "site doğrulama istiyor, aç ve doğrula" dedi; dokununca sayfa açılmadan "Techcareer bağlandı,
telefonda bağlı" oldu. "Telefonumda uygulaması yok, neye bağlandı, doğrulama nerede? Bu lojik baştan hatalı." HAKLI.
Kod okumasıyla doğrulanan neden: `WebLoginScreen` `onNavigationStateChange` içinde `looksLoggedIn(login_url, url)`
(aynı alan + adreste giriş işareti yok) olunca `onConnected()` çağırıyor; yani giriş sayfasından herhangi bir aynı-site
adrese geçmek "bağlandı" sayılıyor. Toptalent'in login_url'i ana sayfa olduğu için açılır açılmaz "bağlandı" der.
Probe da benzer biçimde adres sezgisine dayanıyor. "Telefonda bağlı" sözü de yanıltıcı: oturum uygulamanın kendi
tarayıcısındaki çerezdir, sitenin uygulaması gerekmez.
Yeni kurallar:
- "Bağlı" yalnız OLUMLU KANITLA: her site kaydına `member_url` (yalnız üyelerin görebildiği bir sayfa: profil, hesabım,
  başvurularım). Oturumsuz curl ile bu adresin giriş sayfasına yönlendirdiği ya da giriş formu gösterdiği DOĞRULANIR
  (doğrulanamayan sitede oturum kontrolü "bilinmiyor" kalır, asla "bağlı" değil). İsteğe bağlı `session_cookies`
  (oturum çerezi adları; Android CookieManager ile varlık kontrolü, değer okunmaz/gönderilmez).
- Karar fonksiyonu tek yerde: member_url gizli sayfada açılır; son adres giriş/doğrulama değil, görünür şifre/giriş
  formu yok, doğrulama (captcha/Cloudflare) yok ve (tanımlıysa) oturum çerezi var ise `logged_in`; giriş sayfası ya
  da form görünürse `not_logged_in`; doğrulama görünürse `blocked`; aksi `unknown`. Adres değişimi tek başına kanıt
  değildir. `looksLoggedIn` ile "bağlandı" kararı KALDIRILIR.
- Giriş ekranı: sayfa değiştikçe ve "Girişi tamamladım"a basınca yukarıdaki kontrol çalışır; kanıt yoksa
  "Oturum doğrulanamadı. Giriş yaptıysan birkaç saniye sonra yeniden dene." Doğrulama (blocked) durumunda "Aç ve
  doğrula" giriş ekranını member_url ile açar ki kullanıcı doğrulamayı GÖRSÜN; çözülünce kontrol yeniden çalışır.
- Metinler: "Uygulamada oturum açık", "Uygulamada oturum yok", "Site doğrulama istiyor", "Oturum bilinmiyor";
  Platformlar'da bir kez kısa açıklama: "Oturum bu uygulamanın içindeki tarayıcıda tutulur, sitenin uygulaması
  gerekmez." "Telefonda bağlı" ifadesi kalkar.
- Kapsam: linkedin, indeed, kariyernet, youthall, secretcv, techcareer, toptalent, anbeankampus. Her site için
  member_url ve oturumsuz davranış curl ile doğrulanır (2 sn ara, az istek); sonuç tablo olarak rapora.
- Testler: adres değişimiyle bağlı sayılmaz; Toptalent ana sayfası bağlı sayılmaz; kanıt varken bağlı; doğrulama
  sayfası blocked; giriş ekranında kanıtsız "Girişi tamamladım" bağlamaz.

## "Girişi tamamladım" çalışmıyor (2026-12-14 16:05)

Kullanıcı: "Sitedeyim, profilim açık, Girişi tamamladım'a basıyorum, olmuyor." Kod okumasıyla bulunan kusurlar
(WebLoginScreen.check, nav.sessionDecision):
1. Her sayfa geçişinde otomatik kontrol `busyCheck`i 25 sn'ye kadar tutuyor; bu sırada düğmeye basmak sessizce
   `return` ediyor: geri bildirim yok. Düzeltme: düğme uçuştaki kontrole katılır (aynı promise), dönen düğme ve sonuç
   mesajı gösterilir; basış asla sessiz kalmaz.
2. `onMember` katı eşitlik: üye sayfası aynı site içinde başka bir adrese (dil öneki, sorgu, SPA yönlendirmesi) geçerse
   "bilinmiyor". Üye sayfası oturumsuzken girişe yönlendirdiği DOĞRULANMIŞ olduğundan kanıt şudur: member_url açıldı,
   son adres aynı sitede, giriş/doğrulama adresi değil, görünür şifre alanı yok, sayfa yerleşti (ve tanımlıysa oturum
   çerezi var). Tam adres eşitliği aranmaz.
3. Görünür e-posta alanı tek başına "oturum yok" sayılmaz (profil ve bülten formlarında da olur); yalnız şifre alanı,
   giriş adresi ya da giriş formu (e-posta + gönder düğmesi + giriş sözcükleri) oturum yok sayılır.
4. Tanı: sonuç mesajı nedeni söyler: "Üye sayfası giriş sayfasına yönlendi", "Sayfada giriş formu var", "Sayfa 25 sn
   içinde açılmadı", "Site doğrulama istiyor". Ayrıca telefon her kontrolün özetini sunucuya yazar:
   `POST /api/live/check-log {site, result, reason, final_host, final_path, flags: {password, email, challenge,
   settled, cookie}}` (çerez değeri, sorgu dizesi, sayfa içeriği YOK), kullanıcı başına son 50 kayıt, admin değil
   kullanıcının kendi kaydı; koordinatör sorun incelerken bunu okur.
Testler: uçuşta kontrol varken basış sonuç verir; dil önekli/sorgulu son adres oturum açık; profil sayfasında e-posta
alanı varken oturum açık; şifre alanı varken oturum yok; check-log kaydı ve sızıntı yok.

## Kariyer.net oturum kontrolü: ana sayfa işaretleri (2026-12-14 16:35)

Kariyer.net'te robots'un izin verdiği üye sayfası yok, bu yüzden "oturum bilinmiyor" kalıyordu. Kullanıcı bunu
istemiyor. Yeni yöntem (yalnız member_url olmayan sitelerde): site kaydına `marker_check {url, logged_out: [...],
logged_in: [...]}`; url herkese açık ve robots'un izin verdiği bir sayfa (ana sayfa). Gizli sayfada açılır;
`logged_in` işaretlerinden biri (hesap menüsü, /hesabim ya da /cikis bağlantısı, "Çıkış" metni gibi seçici/metin)
VAR ve `logged_out` işaretlerinin hiçbiri ("Giriş Yap", "Üye Ol" başlık düğmeleri, giriş sayfası bağlantısı) YOK
ise oturum açık; tersi ise oturum yok; ikisi birden ya da hiçbiri ise bilinmiyor. Oturumsuz durum curl ile
doğrulanır (logged_out işaretleri var, logged_in işaretleri yok). Oturumlu işaretler bizim tarafımızda doğrulanamaz:
check-log kaydına hangi işaretlerin bulunduğu (yalnız işaret adı, sayfa metni değil) eklenir; koordinatör kullanıcı
denedikten sonra kayıttan doğrular. Sayfa JS ile çiziliyorsa yerleşmeyi bekle (settled). Testler: oturumsuz fikstür
oturum yok, sentetik oturumlu fikstür oturum açık, karışık fikstür bilinmiyor.

## Konum şartı puanı düşürür; kapalı kaynak ilanları gizlenir (2026-12-14 16:47)

Kullanıcı: "BeyondTrust ilanı aslında İngiltere'de yaşamayı gerektiriyor ('halihazırda İngiltere'de mi yaşıyorsun'
diye soruyor). Bunların puanı bir anda düşmeli. WWR gibi kaynakları kapatınca o ilanlar uygulamada gösterilmesin,
yapay zeka da dikkate almasın."
A) Konum/ikamet/çalışma izni şartı (hat `location-gate`):
- Kullanıcının ülkesi ve izinleri kendi verisinden: Arama Profili/arama planı konumları, Başvuran bilgileri (çalışma
  izni, taşınma isteği). Hiçbir ülke kodda gömülü değil.
- İlandaki şart: (1) kodla, yapay zekasız: açıklama ve başlıkta "must be based/located/reside in X", "X only",
  "X residents", "right to work in X", "eligible to work in X", "not able to sponsor", "US/UK/EU/Canada only",
  saat dilimi şartı ("within UTC-5..-8") vb. kalıplar; ülke/bölge adları normalize. (2) değerlendirme çağrısının mevcut
  JSON çıktısına `location_requirement {regions: [...], residence: bool, work_permit: bool, timezone: str|null}` alanı
  eklenir (yeni çağrı YOK). (3) başvuru formunda motorun gördüğü "Are you currently living in X / located in X /
  authorized to work in X" soruları da sinyal olarak ilan kaydına yazılır (fill-context/answers yolu, yeni çağrı yok).
- Karar kodda: şart var ve kullanıcının ülkesi/izni karşılamıyor (ve kullanıcı o ülkeye taşınmaya açık değil) ise
  puan en çok 15, karar "Uygun değil", gerekçe satırı "İngiltere'de yaşama şartı" gibi Türkçe. Şart belirsizse puan
  düşmez, yalnız uyarı satırı. Mevcut değerlendirilmiş ilanlara yapay zekasız geri dönük uygulama (kod kalıpları ve
  kayıtlı form sinyalleri), sıralama ve Bugün buna göre güncellenir.
B) Kapalı kaynak (hat `disabled-sources`):
- Platformlar'da kapatılan kaynağın ilanları Bugün'de, aramada ve listelerde gösterilmez (silinmez; kaynak yeniden
  açılınca geri gelir). Başvuru yapılmış/kuyrukta/kaydedilmiş ilanlar Başvurularım'da kalır.
- Değerlendirme kuyruğu kapalı kaynak ilanlarını almaz, sürmekte olan değerlendirmeden çıkarır; toplama da o kaynağı
  çalıştırmaz. Asistan bağlamına da girmez. Mobil kaynak aç/kapa sonrası ilan listesi tazelenir.
Testler her iki hatta; gerçek yapay zeka çağrısı yok.

## ÇEKİRDEK AKIŞA DÖNÜŞ (2026-12-16 11:52)

Kullanıcı: "Uygulama amacından çok şaştı. En başta istediğim: İlan al, ATS uyum puanı çıkar, ATS uyum puanını
arttır, ilana başvur; bunları otomatikleştirmek. Yanında Türkiye'de kişiyle uyumlu şirketlere mail (teknokent).
Claude sohbetiyle de yapılabilir, hatta daha iyi; ama bağlam kaybı, AI slop ve token bitmesi yüzünden iki sistemi
birleştirmek istedim: belirli işleri otomatikleştirip token maliyetini ve bağlam kaybını azaltmak, sloptan kaçmak."
İlkeler (her yeni işte geçerli):
- Ürün = 4 adımlık hat + teknokent e-postası. Yan özellik (tema, balon, site profilleri, platform cilası) YENİ İŞ
  ALMAZ; yalnız hata düzeltmesi.
- Kodla yapılabilen her şey kodla, 0 token: toplama, ATS puanı, anahtar kelime eşleşmesi, CV bölümü seçimi, form
  doldurma, konum/seviye süzgeci. Yapay zeka yalnız yazı için ve ilan başına sabit, küçük, ölçülen bütçeyle.
- Durum uygulamada tutulur (ilan, puan, paket, başvuru): Claude sohbeti bağlamı taşımak zorunda kalmaz; sohbet
  MCP araçlarıyla bu durumu okur ve adımları tetikler.
- Her adım ölçülür ve kullanıcıya sayıyla gösterilir: ATS önce -> sonra, eklenen anahtar kelimeler, ilan başına
  yapay zeka çağrısı, başvuru sayısı.
Ölçülen durum (2026-12-16, kullanıcı 1): 740 ilan, hepsinde ATS puanı var; ortalama temel 54, uyarlanmış 54;
723/740 ilanda uyarlanmış puan temel puanla AYNI. Yani "puanı arttır" adımı fiilen çalışmıyor. 12 paket, 0 başvuru.

## ATS "puanı arttır" adımının yeniden kurulması (2026-12-16 11:55)

Teşhis (hare, ~/.jcode/scratch/diag.py ile kanıtlı): (1) puan yalnız beceri kümesi üyeliğini ödüllendirir; (2) "temel"
metin envanterin TAMAMI, uyarlama yalnız seçip atar, bu yüzden uyarlanmış ⊆ temel ve puan artamaz; (3) envanterde
olmayan beceri eklenemez (Kural 7); (4) gönderilen paket CV'si (yapay zeka, Hayat Belgesi) hiç puanlanmıyor, gösterilen
"sonra" puanı gönderilen CV'yi temsil etmiyor; (5) satır içi "Nice to have: X, Y" tercih sayılmıyor.
Yeni tanım (her kullanıcıya kendi verisiyle, gömülü değer yok):
- `ats.base`: kullanıcının GERÇEK mevcut CV'si (yüklediği CV.pdf metni; yoksa envanterin tamamı, `source: "inventory"`
  işaretiyle). Kaynak `source: "cv_pdf" | "inventory"`.
- `ats.potential` (kod, 0 token): Hayat Belgesi/envanterde OLAN ama temel CV'de OLMAYAN ve ilanın istediği beceriler
  (`addable`) eklenirse ulaşılacak puan. `{score, addable_labels}`. Listede "54 -> 71 mümkün" gösterimi buradan.
- `ats.missing`: ilanın istediği ama kişide hiç olmayan beceriler (eklenmez; kullanıcıya "Hayat Belgende yok" diye
  gösterilir, biliyorsa Hayat Belgesine kendisi ekler).
- `ats.packet` (paket üretilince): gönderilen CV metni score_job ile puanlanır. `{score, added_labels, still_missing,
  ai_calls}`. Paket üretimi `addable` listesini zorunlu girdi alır; çıktıda her addable beceri yoksa kod, Hayat
  Belgesindeki olguya dayanarak beceriler bölümüne ekler (uydurma yok). İlanın yazımını aynala (ilan "Golang" diyorsa
  ve kişi Go biliyorsa "Go (Golang)"), gerçek ATS'ler kelime arar.
- `ats_score` = packet varsa packet.score, yoksa base.score. Ölçüm ve gösterim: "ATS 54 -> 71 · eklenen: Kafka,
  Docker · eksik: AWS".
- Token: paket başına yapay zeka çağrısı sayılır ve `ai_calls` olarak saklanır; hedef en çok 2 (CV yazımı + gerekirse
  tek düzeltme). finalize_text'in ek validate/üslup çağrıları paket CV yolunda kod denetimiyle değiştirilir (form
  cevaplarındaki gibi). Gerçek sağlayıcı testte ÇAĞRILMAZ.
- (5) satır içi "Nice to have/Preferred/Artı/Tercihen: ..." tercih olarak ayrıştırılır.
- Geri dönük: mevcut 740 ilanın base/potential/missing değerleri yapay zekasız yeniden hesaplanır; mevcut 12 paketin
  CV metni puanlanıp `ats.packet` yazılır (yapay zekasız).
- Mobil: kartta "ATS 54" ve uygunsa "-> 71 mümkün"; ilan detayında önce/sonra satırı, eklenen ve eksik beceriler;
  paket hazırsa "Gönderilecek CV: 71". Sürüm 1.5.9 / versionCode 25.

## MASAÜSTÜ ÜRÜN: mobil ve platform işi kalkıyor (2026-12-16 12:00)

Kullanıcı: "Uygulamayı bu isteğime göre güncelle. Platform işini kaldır, mobil uygulama olmasın, yalnız masaüstü
uygulaması olsun; bu sayede Claude Desktop bağlanabilir. Kapsamlı bir düzenleme yap, gereksiz yerleri kaldır."
Önceki durum etiketi: `before-desktop-2026-12-16`. Hedef ürün: ÇEKİRDEK AKIŞ (ilan al, ATS puanı, puanı arttır,
başvur) + teknokent e-postası; Claude Desktop düşünür, uygulama durumu tutar ve kodla yapılabilen her şeyi yapar.
Biçim:
- Sunucu kalır (çok kullanıcılı, arkadaşlar). Arayüz = sunucu adresindeki web uygulaması; Chrome/Edge'de "Uygulamayı
  yükle" ile masaüstü uygulaması olarak açılır (PWA, kendi penceresi). Geniş ekran düzeni (kenar çubuğu) esas.
- Claude Desktop mevcut uzak MCP bağlayıcısıyla bağlanır (Settings > Connectors > Add custom connector,
  `https://<alan>/mcp`, OAuth). Bağlantı ekranı ve kurulum adımları uygulamada belirgin.
- Form doldurma Chrome/Edge eklentisiyle (motor). Gönder düğmesine her zaman kullanıcı basar; İSTİSNA YOK (LinkedIn
  Easy Apply ve toplu otomatik gönderim istisnaları kalkar, AGENTS.md kural 1 güncellenir).
KALDIRILANLAR (kod silinir; veritabanı tabloları ve kullanıcı verisi SİLİNMEZ, yalnız kullanılmaz):
- Android/yerel: mobile/android yapılandırması, modules/tph-browser, modules/tph-notify, APK derleme ve yayınlama
  (deploy/publish_apk.sh, /indir/*.apk, latest.json, /api/app/version, güncelleme kartı), FCM push, Android bildirim
  yakalama (uygulama içi bildirim LİSTESİ web'de kullanılıyorsa kalır).
- Telefon toplama: phonecollect, refresh, /api/jobs/phone-sources, telefon ingest yolu (eklenti kullanıyorsa kalır,
  kontrol et), arama koşusundaki waiting_phone aşaması.
- Platformlar/site oturumları: weblogin, oturum kontrolleri, app/live (siteler, çerez yükleme, check-log), uygulama içi
  tarayıcı (tarayici, features/browser), paylaşım (share), LinkedIn Easy Apply onayı (onay). Platformlar sayfasından
  yalnız kaynak aç/kapa ve e-posta uyarıları kalır, sayfa adı "Kaynaklar".
- Uygulama içi asistan ve balon (asistan, features/assistant, app/assistant): Claude Desktop onun yerini alır.
- Site profilleri (site-profilleri, features/profiles, app/profiles, motordaki profileFill).
- Toplu başvuru ve otomatik gönderim (toplu, features/batch, app/apply/batches, motordaki batchSubmit,
  batch_auto_submit ayarı).
- Kullanılmayan modüller: hiçbir yerden çağrılmayan backend paketleri (scraping, automation vb. için önce kanıtla:
  rota yok, import yok, betik yok) silinir.
KALANLAR: sunucu kaynakları + e-posta uyarıları ile ilan toplama, ATS hattı (puan, mümkün, paket CV puanı), değerlendirme,
başvuru paketi (CV, ön yazı, form cevapları), kayıtlı cevaplar, başvuru takibi, teknokent kampanyası ve e-posta,
Başvuran bilgileri, Hayat Belgesi, arama planı, sağlayıcılar, arkadaşlar/davet, MCP, eklenti, logo, tema.
MCP hedefi: dört adımın hepsi ve kampanya Claude Desktop'tan çalışır; Claude sohbette yazdığı CV/ön yazı metnini
`save_packet_text` ile kaydedebilir, uygulama KODLA denetler (Hayat Belgesi grounding, üslup), ATS ile puanlar ve PDF
üretir: bu yolda uygulamanın kendi yapay zeka sağlayıcısı HİÇ çağrılmaz.
Dağıtım: kullanıcı onay vermeden sunucuya gönderilmez (arkadaşların Android uygulaması çalışmayı bırakır).

## YEREL MASAÜSTÜ: sunucu kapanıyor, herkes kendi bilgisayarında (2026-12-16 12:57)

Kullanıcı: "Davet koduna falan gerek yok. Herkes kendi masaüstünde, kendi bilgisayarındaki veritabanıyla çalışacak.
Sunucuyu kapatalım." Önceki durum etiketi: `before-local-2026-12-16`. Sunucuda yalnız kullanıcı 1 var (arkadaş kaydı
yok). Sunucu, kullanıcının verisi yerel kuruluma TAŞINIP doğrulanmadan KAPATILMAZ (koordinatör yapar).
Hedef:
- Tek kişilik yerel uygulama. Arka uç 127.0.0.1 üzerinde (sabit varsayılan port, doluysa sonraki), web arayüzünü AYNI
  süreç sunar (derlenmiş web/dist statik). Veri kullanıcının kendi dizininde: Linux `~/.local/share/techparkhunter`,
  macOS `~/Library/Application Support/TechParkHunter`, Windows `%APPDATA%\TechParkHunter` (platformdirs ya da eşdeğeri).
  Giriş, kayıt, davet, arkadaşlar, yönetici, sunucu adresi değiştirme YOK. Tenancy iç yapısı tek kullanıcıyla
  (id 1) kalabilir ama kullanıcıya görünmez; giriş/davet/yönetici kodu ve uçları silinir.
- Claude Desktop yerel MCP ile bağlanır: stdio giriş noktası (`python -m app.mcp.stdio` ya da betik) aynı araçları
  aynı yerel veritabanında çalıştırır; OAuth/uzak bağlayıcı kodu silinir. Uygulamada "Claude Desktop'a bağla"
  düğmesi kullanıcının claude_desktop_config.json dosyasına (OS'e göre yolu bul) `techparkhunter` girdisini ekler:
  önce yedek alır, mevcut diğer girdilere dokunmaz, sonra "Claude Desktop'u yeniden başlat" der.
- Başlatıcı: tek tık. Linux için .desktop kısayolu + başlatma betiği (arka ucu başlatır, hazır olunca Chrome/Edge/
  Chromium `--app=http://127.0.0.1:<port>` penceresi açar, yoksa varsayılan tarayıcı). Kurulum betiği: uv ile
  bağımlılıklar, Playwright chromium (kaynak toplayıcılar için), web derlemesi, kısayol. Windows/macOS paketleme
  kullanıcı işletim sistemlerini söyleyince ayrı iş.
- Her zaman açık sunucu varsayımları kalkar: zamanlı arama, gelen kutusu kontrolü ve kampanya gönderim kuyruğu
  uygulama açıkken çalışır; kapanınca kaldığı yerden sürer. Web push ve FCM kalkar; uygulama içi bildirim listesi kalır.
- Eklenti varsayılan sunucu adresi `http://127.0.0.1:<port>`; ayarda değiştirilebilir.
- deploy/ altındaki Docker, Caddy, sync.sh, pull_backup.sh: veri taşındıktan sonra koordinatör siler; çalışanlar
  dokunmaz. Taşıma için var olan /api/export ve /api/import kullanılır (sırlar taşınmaz, kullanıcı yeniden girer).
- Gönder düğmesine her zaman kullanıcı basar (kural 1, istisna yok); sırlar kasada; yalnız Hayat Belgesi olguları.
