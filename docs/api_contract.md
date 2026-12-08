# API Sözleşmesi (v2)

Arayüz (`ui`) bu sözleşmeye göre yazılır; backend hatları bu uç noktaları
uygular. Bir uç nokta değişecekse koordinatöre haber verilir ve bu dosya
güncellenir. Tüm uç noktalar `/api` altında, JSON, `Authorization: Bearer
<token>` ister (`/api/auth/*` ve `/health` hariç). Hata gövdesi:
`{"detail": "Türkçe açıklama"}`.

## Giriş ve platform (`platform`)

| Yöntem | Yol | Açıklama |
|---|---|---|
| GET | `/api/auth/status` | `{"initialized": bool, "setup_code_required": bool}` |
| POST | `/api/auth/setup` | `{"password", "setup_code"}` yalnızca ilk kez (kod: `TPH_SETUP_CODE` ya da sunucuda `data/setup_code.txt`); `{"token"}` döner |
| POST | `/api/auth/login` | `{"password"}` → `{"token", "expires_at"}`; hız sınırlı |
| POST | `/api/auth/logout` | token'ı iptal eder |
| GET | `/api/settings` | sırsız ayarlar (aşağıdaki anahtarlar) |
| PUT | `/api/settings` | kısmi güncelleme |
| GET | `/api/secrets` | `[{"name", "set": bool, "updated_at"}]`; değer ASLA dönmez |
| PUT | `/api/secrets/{name}` | `{"value"}` yazar |
| DELETE | `/api/secrets/{name}` | siler |
| GET | `/api/export` | zip indirir (sırsız) |
| POST | `/api/import` | zip yükler (multipart), özet döner |
| GET | `/api/applications` | birleşik başvuru geçmişi (içe aktarılanlar dahil). Satırlara `packet_id` (şirket eşleşen paket ya da `null`) eklenir |
| GET | `/api/applications?grouped=1` | normalize şirket adına göre gruplar: `[{company, positions[], channels[], status (en ileri), first_applied_at, last_applied_at, count, items[]}]` |
| POST | `/api/push/subscribe` | Web Push aboneliği kaydeder |
| GET | `/api/push/vapid-key` | açık VAPID anahtarı |
| POST | `/api/push/devices` | `{token, platform: "android"\|"ios", app_version}` mobil FCM cihaz kaydı (upsert) |
| DELETE | `/api/push/devices/{token}` | cihazı siler |
| PUT | `/api/push/fcm` | Firebase hizmet hesabı JSON'u (gövde doğrudan JSON; `type=service_account`, `project_id`, `private_key` zorunlu). SecretStore `fcm_service_account`; geri döndürülmez. 400 geçersizse |
| DELETE | `/api/push/fcm` | hizmet hesabını siler |
| GET | `/api/push/status` | `{web_push, fcm_configured, fcm_project_id, devices: [{platform, app_version, created_at, last_seen}]}` (token dönmez) |
| GET | `/api/notifications?since=&limit=` | bildirim kutusu `[{id, title, body, url, created_at, read_at}]`, yeniden eskiye; `since` ISO zaman (>), `limit` 1-200 (50) |
| POST | `/api/notifications/read` | `{ids: []}` -> `{updated}` |
| GET | `/api/app/version` | `{version, apk_url, notes, published_at}`; `APK_DIR/latest.json` yoksa `{version: null}`. Giriş gerekir. APK `/indir/<dosya>` altından iner |

`send_push(title, body, url)` her çağrıda `notifications`'a yazar, Web Push ve FCM'e (hizmet hesabı varsa) ayrı ayrı yollar; biri bozuksa diğeri etkilenmez. FCM'de UNREGISTERED/NOT_FOUND/INVALID_ARGUMENT cevabı veren token silinir. `url` uygulama içi yoldur (`/ilan/{id}`, `/canli/{id}`, `/onay`).

Ayar anahtarları (varsayılanlar): `ai_eval_threshold` (40),
`outreach_threshold` (70), `daily_invite_limit` (10), `daily_email_limit` (10),
`cv_retention_days` (30), `collect_times` (["08:30", "13:30", "19:30"]),
`phone_cv_cache` (10, istemcide uygulanır).

## Yapay zeka, profil, Hayat Belgesi (`core-ai`)

| Yöntem | Yol | Açıklama |
|---|---|---|
| GET/PUT | `/api/profile/prompt` | Arama Profili `{"text", "updated_at"}` |
| GET | `/api/knowledge/docs` | yüklenen belgeler `[{id, filename, kind, size, created_at}]` |
| POST | `/api/knowledge/docs` | multipart .md/.txt/.pdf yükleme |
| DELETE | `/api/knowledge/docs/{id}` | siler |
| POST | `/api/knowledge/enrich` | linkleri okuyup öneri üretir (arka plan) |
| GET | `/api/knowledge/suggestions` | `[{id, source_url, text, status}]` |
| POST | `/api/knowledge/suggestions/{id}/accept` / `reject` | onay/ret |
| GET | `/api/ai/providers` | `[{id, type, mode, label, status}]` (anahtar dönmez) |
| POST | `/api/ai/providers` | `{"type": "anthropic"\|"openai"\|"gemini", "mode": "api_key"\|"cli", "label", "secret": "..."}` |
| POST | `/api/ai/providers/{id}/test` | bağlantı denemesi |
| DELETE | `/api/ai/providers/{id}` | siler |
| GET/PUT | `/api/ai/routing` | GET: `{"evaluate": id\|null, "cv": ..., "cover_letter": ..., "answers": ..., "outreach": ..., "alerts": ..., "enrich": ..., "validate": ..., "models": {"evaluate": model\|null, ... aynı 8 görev}}`. PUT gövdesi `{görev: id\|null}` (eski biçim) ve isteğe bağlı `"models": {görev: model\|null}`; GET yanıtı olduğu gibi PUT'a verilebilir. Yanıt GET ile aynı biçimdedir. Bkz. "Görev bazlı model" |
| POST | `/api/ai/routing/preset` | `{"provider_id": id, "tasks": [...]?}` önerilen model dağılımını uygular, GET biçiminde döner. Bilinmeyen sağlayıcı 404, bilinmeyen görev 400 |
| POST | `/api/jobs/{id}/evaluate` | yapay zeka değerlendirmesi (puan, gerekçe, riskler, karar) |
| POST | `/api/jobs/evaluate` | toplu değerlendirme `{force, limit}`: `ai_eval_threshold` üstündeki ilanlar |
| GET | `/api/knowledge/enrich` | zenginleştirme işinin durumu |

### Görev bazlı model

`ai_routing` tablosunda görev başına boş geçilebilir `model` vardır. Görevde model varsa
sağlayıcı o modelle kurulur, yoksa sağlayıcının kendi `model` alanı, o da yoksa bağdaştırıcı
varsayılanı kullanılır. Eski GET/PUT biçimi bozulmadı: görev anahtarları aynen durur, model bilgisi
ek `models` anahtarındadır (istemciler görev listesini sabit `TASKS` ile gezmeli, `models`'i görev sanmamalı).
PUT'ta bir görevin sağlayıcısı değişir ve `models` verilmezse o görevin modeli sıfırlanır; sağlayıcı
aynıysa korunur. Model boşluksuz en çok 100 karakter; sağlayıcısız göreve model verilemez (400).

Örnek `POST /api/ai/routing/preset` `{"provider_id": "a1b2c3d4e5f6", "tasks": ["cv", "alerts"]}` (anthropic + cli):

```json
{"evaluate": null, "cv": "a1b2c3d4e5f6", "cover_letter": null, "answers": null,
 "outreach": null, "alerts": "a1b2c3d4e5f6", "enrich": null, "validate": null,
 "models": {"evaluate": null, "cv": "opus", "cover_letter": null, "answers": null,
            "outreach": null, "alerts": "claude-haiku-5-5", "enrich": null, "validate": null}}
```

Katmanlar (kod: `backend/app/ai/providers/presets.py`): kalite = cv, cover_letter; orta = evaluate,
answers, outreach, validate, enrich; hacim = alerts.

| type + mode | kalite | orta | hacim |
|---|---|---|---|
| anthropic + api_key | claude-opus-5-5 | claude-sonnet-5-5 | claude-haiku-5-5 |
| anthropic + cli | opus | sonnet | claude-haiku-5-5 (`claude --help` takma ad olarak yalnızca opus/sonnet sayar) |
| openai + api_key / cli | gpt-6.2-astra | gpt-6.2-sol | gpt-6-luna |
| gemini + api_key / cli | gemini-4-hydrogen (ücretsiz anahtarda carbon çalışmaz; ücretli hesapta elle `gemini-4-carbon`) | gemini-4-hydrogen | gemini-3.5-flash-lite |

Kaynaklar: platform.claude.com/docs/en/models/overview, developers.openai.com/api/docs/models,
aistudio.google.com/docs/latest-model. API varsayılanları: openai `gpt-6.2-sol`, gemini `gemini-4-hydrogen`.

`ai_eval` biçimi: `{score, decision: apply|maybe|skip, reasons[], reason, risks[], evaluated_at}`.
Sağlayıcı atanmamışsa 409, sağlayıcı hatasında 502. Routing anahtarlarına `validate`
eklenmiştir. İlan özetinde `ats.signals` (bilgi amaçlı işaretler) vardır;
`ats.knockouts` artık boş döner.

## İlanlar ve kaynaklar (`sources` + mevcut)

| Yöntem | Yol | Açıklama |
|---|---|---|
| GET | `/api/jobs` | mevcut; ek filtre `decision` (apply/maybe/skip) |
| POST | `/api/jobs/manual` | `{"url"?, "text"?, "title"?, "company"?, "location"?}`: kullanıcının bulduğu ilanı ekler; URL verilirse sayfayı okur, metin verilirse onu kullanır; puanlayıp `{"id"}` döner |
| GET/PATCH | `/api/jobs/{id}` | mevcut |
| POST | `/api/jobs/collect` | mevcut, girişli kaynaklar dahil |
| GET | `/api/jobs/sources` | kaynak listesi ve durumu (oturum var mı) |
| PUT | `/api/jobs/sources/{id}` | aç/kapat, sorgular |
| GET | `/api/alerts` | önerilen ve aktif iş alarmları |
| POST | `/api/alerts/{id}/approve` / `reject` | alarmı kur / reddet |
| GET | `/api/companies...` | mevcut teknokent uç noktaları |

## Başvuru paketi ve canlı görünüm (`apply`, Faz 3)

| Yöntem | Yol | Açıklama |
|---|---|---|
| GET/PUT | `/api/applicant` | başvuran bilgileri `{"values": {first_name, middle_name, last_name, email, phone, city, district, postal_code, country, address, linkedin, github, portfolio, headline, current_company, university, degree, graduation_year, pronouns}, "fields": [{key,label}]}`; PUT `{"values": {...}}` (şifre/TC anahtarları 422) |
| POST | `/api/jobs/{id}/packet` | `{force?}` arka planda üretimi başlatır, hemen paketi döner (`status: generating`). Başvurulmuş ilanda 409 |
| GET | `/api/jobs/{id}/packet` | ilanın son paketi (yoksa 404); `status` `generating\|ready\|failed\|applied` olana kadar yokla |
| GET/PATCH | `/api/packets/{id}` | görüntüle / `{cover_letter?, answers?}` düzenle (doğrulayıcıdan geçmez; `edit_warnings` döner) |
| GET | `/api/packets/{id}/cv.pdf` | ilana özel tek sayfa CV |
| POST | `/api/packets/{id}/fill` | `{confirm_company_duplicate?: bool}` → `{session_id, state}`. Paket hazır değilse / ilana başvurulmuşsa / şirket daha önce başvurulmuş ve onay yoksa 409; tarayıcı meşgulse 409 |
| POST | `/api/packets/{id}/applied` | kullanıcı başvurduğunu bildirir (otomatik algılama da var) |
| GET | `/api/live/sessions` | açık/yakın zamanda kapanan oturumlar |
| GET/DELETE | `/api/live/{session_id}` | oturum bilgisi `{id, kind: fill\|login, state, reason, report, url, ...}` / kapat |
| POST | `/api/live/login` | `{"site": "linkedin"\|"indeed"\|"kariyernet"\|"youthall"}` → `{session_id}`; giriş sayfasını açar, kullanıcı telefondan girer |
| WS | `/api/live/{session_id}?token=...` | sunucu: binary JPEG kareler + metin `{"type":"state","state","reason"}`; istemci: `{"type":"tap","x","y"}` (0-1 oransal), `{"type":"scroll","dy"}`, `{"type":"text","value"}`, `{"type":"key","key":"Enter\|Tab\|Backspace\|Escape"}`. Geçersiz token: kapanış kodu 4401, oturum yok: 4404 |

Paket biçimi: `{id, job_id, status, lang, cv_path, cv_url, cv, cv_info, cover_letter, answers: [{key, question, answer, source: life_doc|profile|user}], removed: [{section, text, reasons}], warnings[], edit_warnings[], company_duplicate[], company, title, apply_url, error, user_edited, created_at, applied_at}`.
Canlı oturum yanıtları (`GET /api/live/{id}`, `/api/live/sessions`) `kind: "apply"|"login"` ve `site` taşır; "Başvur'a sen bas" uyarısı yalnızca `apply` için gösterilir.
Oturum durumları: `starting, filling, ready (son adımda durdu), needs_user, waiting_user (giriş), applied, closed, error`.
Ayar: `live_idle_minutes` (15). Paket CV'leri `data/applications/packets/` altında; başvurulmamışlar `cv_retention_days` sonunda silinir.

## Onay kuyruğu ve outreach (`outreach`, Faz 3)

Kuyruk öğesi: `{id, type: email|linkedin_invite, status, job_id, job_title, company, to, to_addr,
contact_name, contact_title, profile_url, subject, body, attachment_name, without_note, warnings[], error,
created_at, approved_at, sent_at, reply_at}`. `status`: `draft` (onay bekler), `approved` (sırada),
`sending`, `sent`, `failed`, `replied`, `bounced`. LinkedIn notu en çok 300 karakter.

| Yöntem | Yol | Açıklama |
|---|---|---|
| GET | `/api/queue?type=email\|linkedin_invite&status=` | varsayılan: `draft,approved,sending,failed`; `status=all` hepsi |
| PATCH | `/api/queue/{id}` | `{subject?, body?, to_addr?, without_note?}` yalnızca taslak/hatalıyı düzenler (409 aksi halde); `{"status":"draft"}` onaylı ve gönderilmemişi geri çeker |
| DELETE | `/api/queue/{id}` | siler (gönderilmiş/gönderilmekte olan silinemez, 409) |
| POST | `/api/queue/approve` | `{"ids": [...]}` → `{queued, ids, rejected: [{id, reason}], progress}`. Doğrulanan taslaklar `approved` olur ve arka planda sırayla gönderilir |
| GET | `/api/queue/progress` | `{sent, total, queued, running, limits: {email: {limit, sent, remaining}, linkedin_invite: {...}}, linkedin_pause: {reason, message, until} \| null, note_quota_exhausted, login_wall}` |
| POST | `/api/queue/linkedin/resume` | LinkedIn duraklatmasını kullanıcı kaldırır |
| POST | `/api/jobs/{id}/outreach` | `{force?, ensure_packet?}` İK bulur, taslak üretir → `{created: [ids], skipped: [neden], notes, contacts}`. Eşiğin (`outreach_threshold`) altı atlanır (`force` ile geçilir); sağlayıcı yoksa 409 |
| GET | `/api/jobs/{id}/outreach` | bulunan kişiler ve bu ilanın kuyruk öğeleri |
| GET | `/api/outreach/inbox` | `{configured, ok, checked_at, replies, bounces, auto_replies, error}` |
| POST | `/api/outreach/inbox/check` | gelen kutusunu hemen tarar |

Zamanlanmış işler: `outreach_drafts` (3 saatte bir, eşik üstü ilanlar), `outreach_send`
(10 dk, günlük limit ve LinkedIn duraklatması elverdikçe kalan onaylıları sürdürür),
`outreach_inbox` (15 dk, IMAP). Kodla garanti: yalnızca `approved` öğe gönderilir; günlük
`daily_email_limit`/`daily_invite_limit` gönderme fonksiyonlarında zorunlu; gönderimler 2-5 dk
aralıklı; LinkedIn haftalık limit/uyarı/captcha/giriş duvarında hemen durur, push gider; aynı
adres/şirkete ikinci mail yazılmaz (outbox geçmişi + kuyruk).
