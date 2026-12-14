# API Sözleşmesi (v2)

Arayüz (`ui`) bu sözleşmeye göre yazılır; backend hatları bu uç noktaları
uygular. Bir uç nokta değişecekse koordinatöre haber verilir ve bu dosya
güncellenir. Tüm uç noktalar `/api` altında, JSON, `Authorization: Bearer
<token>` ister (`/api/auth/*` ve `/health` hariç). Hata gövdesi:
`{"detail": "Türkçe açıklama"}`.

## Giriş ve platform (`platform`)

| Yöntem | Yol | Açıklama |
|---|---|---|
| GET | `/api/auth/status` | `{"initialized": bool, "setup_code_required": bool, "registration": "invite"}` |
| POST | `/api/auth/setup` | `{setup_code, email, name, password}` yalnızca ilk kez (kod: `TPH_SETUP_CODE` ya da sunucuda `data/setup_code.txt`); ilk yöneticiyi kurar, `{token, expires_at, user}`. 409 kuruluysa, 403 kod hatalı |
| POST | `/api/auth/login` | `{email, password}` → `{token, expires_at, user}`; hız sınırlı (5 hatalı deneme / 5 dk / IP → 429). Geçiş dönemi (1.0.x): `email` verilmezse yalnızca ilk yönetici şifreyle girer. 401 hatalı |
| POST | `/api/auth/register` | `{invite_code, email, name, password}` → `{token, expires_at, user}`. Davet tek kullanımlık, 7 gün geçerli (403 geçersiz/kullanılmış/süresi dolmuş); e-posta küçük harfe çevrilir, benzersiz (409); şifre en az 8 (400) |
| GET | `/api/auth/me` | `{id, email, name, is_admin, created_at}` (giriş gerekir) |
| POST | `/api/auth/logout` | token'ı iptal eder |
| POST | `/api/auth/password` | `{current_password, new_password}` → `{ok}`; diğer cihazlardaki oturumlar kapanır, bu oturum kalır. Yanlış mevcut şifre **403** `"Şifre hatalı."` |
| POST | `/api/admin/invites` | yönetici: `{note?}` → `{code, note, created_at, expires_at, used_by: null}` |
| GET | `/api/admin/invites` | yönetici: davet listesi (yeniden eskiye), `used_by` kullanıcı id ya da `null` |
| DELETE | `/api/admin/invites/{code}` | yönetici: daveti siler (404 yoksa) |
| GET | `/api/admin/users` | yönetici: `[{id, email, name, is_admin, created_at, last_seen}]` |
| DELETE | `/api/admin/users/{id}` | yönetici: kullanıcıyı ve bütün verisini (dizini) siler; kendini silemez (400), 404 yoksa |
| DELETE | `/api/account` | `{password}`: isteyen kullanıcının hesabı ve veri dizini silinir. Yanlış şifre **403** `"Şifre hatalı."`; yönetici kendini silemez (400) |
| GET | `/api/settings` | sırsız ayarlar (aşağıdaki anahtarlar) |
| PUT | `/api/settings` | kısmi güncelleme |
| GET | `/api/secrets` | `[{"name", "set": bool, "updated_at"}]`; değer ASLA dönmez |
| PUT | `/api/secrets/{name}` | `{"value"}` yazar |
| DELETE | `/api/secrets/{name}` | siler |
| GET | `/api/export` | zip indirir (sırsız) |
| POST | `/api/import` | zip yükler (multipart), özet döner |
| GET | `/api/applications` | birleşik başvuru geçmişi (içe aktarılanlar dahil). Satırlara `packet_id` (şirket eşleşen paket ya da `null`) ve `stage` (`applied\|replied\|interview\|offer\|rejected\|withdrawn`) eklenir. Ayrıntı: "Başvuru aşamaları" |
| GET | `/api/applications?grouped=1` | normalize şirket adına göre gruplar: `[{company, positions[], channels[], status (en ileri), stage (en ileri aşama), first_applied_at, last_applied_at, count, items[]}]` |
| POST | `/api/push/subscribe` | Web Push aboneliği kaydeder |
| GET | `/api/push/vapid-key` | açık VAPID anahtarı |
| POST | `/api/push/devices` | `{token, platform: "android"\|"ios", app_version}` mobil FCM cihaz kaydı (upsert) |
| DELETE | `/api/push/devices/{token}` | cihazı siler |
| PUT | `/api/push/fcm` | Firebase hizmet hesabı JSON'u (gövde doğrudan JSON; `type=service_account`, `project_id`, `private_key` zorunlu). SecretStore `fcm_service_account`; geri döndürülmez. 400 geçersizse |
| DELETE | `/api/push/fcm` | hizmet hesabını siler |
| GET | `/api/push/status` | `{web_push, fcm_configured, fcm_project_id, devices: [{platform, app_version, created_at, last_seen}]}` (token dönmez) |
| GET | `/api/notifications?since=&limit=` | bildirim kutusu `[{id, title, body, url, created_at, read_at}]`, yeniden eskiye; `since` ISO zaman (>), `limit` 1-200 (50) |
| POST | `/api/notifications/read` | `{ids: []}` -> `{updated}` |
| GET | `/api/app/version` | Tek APK: `{version, apk_url, notes, published_at}`; `APK_DIR/latest.json` yoksa `{version: null}`. Eski istemci uyumu için yanıtta ayrıca `apk_url_notify` (= apk_url), `variant: "notify"` ve `notify: {version, apk_url, notes}` (aynı değerler) döner. `?variant=` yok sayılır (400 yok). `latest.json` içindeki eski `notify` bloğu ve `apk_url_notify` okunmaz. Giriş gerekir. APK `/indir/<dosya>` altından iner |

`send_push(title, body, url)` her çağrıda `notifications`'a yazar, Web Push ve FCM'e (hizmet hesabı varsa) ayrı ayrı yollar; biri bozuksa diğeri etkilenmez. FCM'de UNREGISTERED/NOT_FOUND/INVALID_ARGUMENT cevabı veren token silinir. `url` uygulama içi yoldur (`/ilan/{id}`, `/canli/{id}`, `/onay`).

Ayar anahtarları (varsayılanlar): `ai_eval_threshold` (40),
`outreach_threshold` (70), `daily_invite_limit` (10), `daily_email_limit` (10),
`cv_retention_days` (30), `collect_times` (["08:30", "13:30", "19:30"]),
`phone_cv_cache` (10, istemcide uygulanır), `search_schedule` ({"enabled": false, "times": ["09:00"]}, bkz.
"Arama çalışmaları"). `collect_times` artık zamanlayıcıda kullanılmaz (geriye uyum için okunur/yazılır).
`auto_packet_daily_limit` kaldırıldı: PUT'ta gelirse yok sayılır (400 değil), GET'te dönmez.

### Çok kullanıcı (Faz A)

- `user` nesnesi her yerde `GET /api/auth/me` biçimindedir. Yönetici olmayanın `/api/admin/*`
  çağrısı **403**.
- **401 yalnızca eksik/geçersiz/süresi dolmuş belirteç içindir** (istemci 401'de oturumu kapatır).
  Oturum açıkken şifre doğrulayan uçlarda (`DELETE /api/account`, `POST /api/auth/password`)
  yanlış şifre **403** `{"detail": "Şifre hatalı."}` döner.
- Diğer bütün uçların istek/yanıt biçimi değişmedi; her istek yalnızca belirtecin sahibinin
  verisini görür (kullanıcı başına ayrı SQLite + veri dizini). Dışa/içe aktarma yalnızca
  isteği yapan kullanıcıyı kapsar. Kişiye özel varsayılan yok: yeni hesapta Arama Profili,
  Hayat Belgesi ve başvuran bilgileri boştur; ana firma listesi ve ortak ilanlar gelir.
- Sırlar (`/api/secrets`, yapay zeka anahtarları, Gmail uygulama şifresi) kullanıcı başınadır.
  Sunucu düzeyi FCM hizmet hesabı ortaktır: `PUT/DELETE /api/push/fcm` yönetici olmayana **403**.
  Push cihazları ve bildirimler kullanıcı başına; aynı cihaz belirteci başka hesapta
  kaydedilirse eski hesaptan düşer.
- Canlı görünüm: oturumlar sahibine bağlıdır; başkasının oturumu HTTP'de 404, WebSocket
  `?token=` ile 4404 (geçersiz belirteç 4401). Tek tarayıcı kilidi globaldir: başka kullanıcının
  açık canlı oturumu varken yeni oturum 409.
- MCP: onay sayfası e-posta + şifre ister; MCP belirteci onaylayan kullanıcıya bağlıdır ve
  araçlar o kullanıcının verisinde çalışır. `/api/mcp/clients` yalnız kendi bağlı istemcilerini
  listeler/iptal eder (başkasınınki 404).
- `/api/ai/email-preview/{id}` ve `/api/ai/send-email` (eski v2 şirket maili şablonu ilk hesabın
  kişisel metnidir) diğer kullanıcılara **409**.

## Yapay zeka, profil, Hayat Belgesi (`core-ai`)

| Yöntem | Yol | Açıklama |
|---|---|---|
| GET/PUT | `/api/profile/prompt` | Arama Profili `{"text", "updated_at"}` |
| GET | `/api/knowledge/docs` | yüklenen belgeler `[{id, filename, kind, size, created_at}]` |
| POST | `/api/knowledge/docs` | multipart .md/.txt/.pdf yükleme |
| DELETE | `/api/knowledge/docs/{id}` | siler |
| POST | `/api/knowledge/enrich` | linkleri okuyup öneri üretir (arka plan) |
| GET | `/api/knowledge/suggestions` | düz dizi `[{id, source_url, text, evidence, status, created_at}]`, `?status=pending\|accepted\|rejected`. `status` pending/accepted/rejected |
| POST | `/api/knowledge/suggestions/{id}/accept` / `reject` | karar verilen öneriyi aynı biçimde tek nesne döner: `{id, source_url, text, evidence, status, created_at}` (`status` accepted ya da rejected). Kabul, metni "Onaylanan eklemeler" belgesine kaynak adresiyle ekler. Bilinmeyen id 404, zaten karara bağlanmış 409 (`detail` Türkçe metin) |
| GET | `/api/ai/providers` | `[{id, type, mode, label, status}]` (anahtar dönmez) |
| POST | `/api/ai/providers` | `{"type": "anthropic"\|"openai"\|"gemini", "mode": "api_key"\|"cli", "label", "secret": "..."}` |
| POST | `/api/ai/providers/{id}/test` | bağlantı denemesi |
| DELETE | `/api/ai/providers/{id}` | siler |
| GET/PUT | `/api/ai/routing` | GET: `{"evaluate": id\|null, "cv": ..., "cover_letter": ..., "answers": ..., "outreach": ..., "alerts": ..., "enrich": ..., "validate": ..., "assistant": ..., "models": {görev: model\|null, 9 görev}, "thinking": {görev: "off"\|"low"\|"medium"\|"high"\|null, 9 görev}}`. `assistant` atanmamışsa (null) asistan `evaluate`'in sağlayıcısını, modelini ve düşünme seviyesini kullanır. PUT gövdesi `{görev: id\|null}` (eski biçim) ve isteğe bağlı `"models"` ile `"thinking"`; GET yanıtı olduğu gibi PUT'a verilebilir. Yanıt GET ile aynı biçimdedir. Bkz. "Görev bazlı model" ve "Düşünme seviyesi" |
| POST | `/api/ai/routing/preset` | `{"provider_id": id, "tasks": [...]?}` önerilen model ve düşünme seviyesini uygular, GET biçiminde döner. Bilinmeyen sağlayıcı 404, bilinmeyen görev 400 |
| GET | `/api/ai/recommendations` | sağlayıcı başına görev bazlı model + düşünme önerisi (giriş ister). Bkz. "Düşünme seviyesi" |
| POST | `/api/jobs/{id}/evaluate` | yapay zeka uyum puanı (50 + artı/eksi döküm, puansız notlar, karar) |
| POST | `/api/jobs/evaluate` | toplu değerlendirme `{force, limit}`: `ai_eval_threshold` üstündeki ilanlar; `{outdated: true, limit}`: eski yöntemle puanlanmış açık ilanları yeniden puanlar (bkz. "Uyum puanı") |
| GET | `/api/jobs/eval-stats` | `{outdated_evals, evaluated, unevaluated, evaluating}` açık ilanlarda (bkz. "Uyum puanı") |
| POST | `/api/ai/stop` | süren toplu değerlendirmeyi ve arama çalışmasını durdurur; bkz. "Durdurma" |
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
            "outreach": null, "alerts": "claude-haiku-5-5", "enrich": null, "validate": null},
 "thinking": {"evaluate": null, "cv": "high", "cover_letter": null, "answers": null,
              "outreach": null, "alerts": "off", "enrich": null, "validate": null}}
```

### Düşünme seviyesi

Öneri bir tavsiyedir, dayatma değildir: arayüz her sağlayıcı için "bu iş için şu modeli, şu düşünme
seviyesiyle öneriyoruz, çünkü ..." metnini gösterir, kullanıcı tek dokunuşla uygular ya da görev
bazında değiştirir. Veri tek dosyadadır: `backend/app/ai/providers/recommendations.json` (kod
değişmeden güncellenir, `presets.py` okur).

`GET /api/ai/recommendations`:

```json
{"checked_at": "2026-12-08", "thinking_levels": ["off", "low", "medium", "high"],
 "providers": [{"type": "anthropic", "mode": "cli", "label": "Claude (abonelik)",
   "note": "...", "sources": ["https://code.claude.com/docs/en/model-config"],
   "tasks": {"cv": {"model": "opus", "thinking": "high", "reason": "..."},
             "...": "8 görevin hepsi"}}]}
```

`providers` altı kayıttır: `type` anthropic/openai/gemini, `mode` `cli` ya da `api_key`. Katmanlar:
kalite = cv, cover_letter (high); orta = evaluate, validate, enrich (medium), answers, outreach (low);
hacim = alerts (off). Modeller: anthropic cli `opus`/`sonnet`/`claude-haiku-5-5`, api
`claude-opus-5-5`/`claude-sonnet-5-5`/`claude-haiku-5-5`; openai `gpt-6.2-astra`/`gpt-6.2-sol`/`gpt-6-luna`;
gemini (api ve cli) ücretsiz katman hacmine göre ayrılır: cv, cover_letter, enrich `gemini-4-hydrogen`;
evaluate, validate, answers, outreach, alerts `gemini-3.5-flash-lite`. Hydrogen'in ücretsiz günlük
istek sınırı düşüktür, çok sayıda yapılan işler flash-lite'tadır. Not ücretli hesapta değerlendirme ve
doğrulamanın hydrogen'e, CV ve cover letter'ın `gemini-4-carbon`'a alınmasını önerir, sınırlar AI
Studio'da görünür (kaynaklar: ai.google.dev/gemini-api/docs/pricing ve .../rate-limits).
Gerekçeler görevin gerçek işini anlatır: validate yalnızca Hayat Belgesine göre denetler, enrich
Hayat Belgesindeki bağlantıları okuyup onaya düşen olgu önerileri üretir, evaluate ilanı Arama
Profili ve Hayat Belgesine göre puanlar, alerts tanınmayan alarm e-postalarından ilan çıkarır.

**`alerts` görevi (yapay zeka ile alarm okuma):** Gmail alarm toplamada ayrıştırıcı tanınan
gönderenden (linkedin, indeed, kariyer.net, youthall) gelen, ilan içerdiği anlaşılan (ilan
benzeri bağlantı ya da "ilan" konulu) ama kalıba uymayan bir e-postadan 0 ilan çıkarırsa `run_task("alerts")` ile `[{title, company,
location, url}]` çıkarılır (`app/alerts/ai_extract.py`). `url` e-posta metninde birebir geçmiyorsa
ilan atılır. Bülten/pazarlama e-postaları ve "Indeed Başvuru:" başvuru onayları (ilan sayılmaz,
ileride başvuru geçmişine bağlanacak ayrı tür: `parser.analyze().kind == "apply_confirmation"`)
yapay zekaya gönderilmez. Izleme bağlantıları (Indeed `cts.indeed.com`, Kariyer.net `link.kariyer.net/p/te`,
Mandrill) ağa çıkmadan çözülür. Sağlayıcı atanmamışsa sessizce atlanır. Çıkan ilanlar `tags: ["gmail-alarm",
"ai-cikarim"]` taşır.

`ai_routing.thinking` görev başına `off|low|medium|high|null` tutar (null: sağlayıcının varsayılanı).
PUT kuralları `models` ile aynıdır: görevin sağlayıcısı değişir ve `thinking` verilmezse sıfırlanır,
aynıysa korunur, sağlayıcısız göreve verilemez, geçersiz seviye 400. Preset hem modeli hem seviyeyi
uygular. Sağlayıcı seviyeyi desteklemiyorsa (bilinmeyen model, eski model) parametre sessizce atlanır.

| type + mode | Gönderilen | off | Kaynak |
|---|---|---|---|
| anthropic api_key | `output_config={"effort": low\|medium\|high}` | low (5.5 modellerinde düşünme kapatılamaz) | platform.claude.com/docs/en/build-with-claude/effort, .../adaptive-thinking |
| anthropic cli | `claude --effort low\|medium\|high` (`claude --help` ile doğrulandı) | low | code.claude.com/docs/en/model-config |
| openai api_key | Chat Completions `reasoning_effort` | low (GPT-6.2 `none` değerini 400 ile reddeder) | developers.openai.com/api/docs/guides/reasoning |
| openai cli | `codex exec -c model_reasoning_effort="..."` | low | developers.openai.com/codex/config-reference |
| gemini api_key | `ThinkingConfig(thinking_level=LOW\|MEDIUM\|HIGH)` | gemini-4: LOW, gemini-3.5-flash-lite: MINIMAL | ai.google.dev/gemini-api/docs/thinking |
| gemini cli | geçici sistem ayarı `modelConfigs.overrides[].modelConfig.generateContentConfig.thinkingConfig.thinkingLevel` | gemini-4: LOW, 3.5-flash-lite: MINIMAL | github.com/google-gemini/gemini-cli docs/reference/configuration.md (sunucuda denenmeli) |

Eşleme kodu: `backend/app/ai/providers/thinking.py`. Sağlayıcı nesnelerinde `thinking_supported`
seçili modelin seviyeyi iletip iletemeyeceğini söyler. API varsayılanları: openai `gpt-6.2-sol`,
gemini `gemini-4-hydrogen`.

`ai_eval` biçimi: aşağıdaki "Uyum puanı" bölümü. Eski kayıtlar `{score, decision: apply|maybe|skip, reasons[], reason, risks[], evaluated_at}` (score_version yok) okunmaya devam eder. Ön süzgeç kaydında ayrıca `by: "prefilter"` (+ `prefilter: true`) bulunur.

### Uyum puanı (ai_eval sürüm 2)

Puan bir ATS uyum puanıdır: ilanın istedikleri ile Hayat Belgesi (beceri, proje, iş/staj deneyimi, eğitim, dil,
alan bilgisi). Konum, ofis/hibrit/uzaktan, maaş, şirket, başlangıç, vize ve Arama Profili istekleri puana girmez;
`notes`'a puansız yazılır ve yalnız `decision`'ı etkiler. Model kalemleri yazar, `score = clamp(50 + Σpoints, 0, 100)`
kodda hesaplanır (modelin verdiği score yok sayılır). `points` tamsayı -25..+25'e kırpılır, en çok 10 kalem, boş
metinli kalem atılır. `kind`: skill | experience | education | language | project | domain | other (bilinmeyen → other).
`reason` = en büyük artı ve en büyük eksi kalemin özeti (geriye uyum). `by: "ai"`.
Karar da kodda: model yalnız `profile_conflict` sınıflar (none | preference: şehir, çalışma biçimi, maaş gibi tercih
uyumsuzluğu | exclude: Arama Profilinin açık dışlama kuralı, ör. hariç şirket; bilinmeyen değer → none; nedeni
`notes`'ta). `decision`: exclude → skip; score < 40 → skip; score ≥ 60 ve none → apply; diğer → maybe. Modelin
gönderdiği decision yok sayılır.

```json
{"score": 63, "score_version": 2, "base": 50,
 "breakdown": [
   {"points": 12, "kind": "skill", "text": "Python ve FastAPI zorunlu, Hayat Belgesinde var"},
   {"points": 8, "kind": "project", "text": "Örnek Sipariş API projesi REST servis isteğine uyuyor"},
   {"points": -10, "kind": "experience", "text": "3 yıl deneyim isteniyor, 1 yıl staj var"},
   {"points": 3, "kind": "skill", "text": "Docker artı sayılıyor, kişisel projede kullanılmış"}],
 "notes": ["Ankara'da ofisten çalışma isteniyor.", "Maaş belirtilmemiş."],
 "profile_conflict": "preference", "decision": "maybe", "reasons": ["Teknik uyum iyi, deneyim açığı var"],
 "reason": "+12 Python ve FastAPI zorunlu, Hayat Belgesinde var. -10 3 yıl deneyim isteniyor, 1 yıl staj var.",
 "risks": ["Deneyim şartı esnek mi sorulmalı"], "by": "ai",
 "evaluated_at": "2026-12-09T12:30:00+00:00"}
```

- `GET /api/jobs?sort=fit`: SQL'de, limit öncesi: yapay zeka puanlı ilanlar (sürüm fark etmez) `ai_eval.score`
  azalan; sonra değerlendirilmemişler (`ats_score` azalan, `collected_at` azalan); en sonda ön süzgeç kayıtları.
  `sort` yoksa varsayılan sıra (`ats_score` azalan) değişmez. Geçersiz değer 422.
- `POST /api/jobs/evaluate {"outdated": true, "limit": 30}`: kararı olan, `score_version` 2 olmayan, ön süzgeç
  kaydı olmayan, status skipped/applied olmayan ilanları önceki puan azalan sırayla yeniden puanlar. `limit`
  varsayılan 30, üst 100 (1-500 kabul edilir, 100'e indirilir). Sağlayıcı yoksa 409, kullanım sınırında aynı hata
  biçimi; başka değerlendirme sürüyorsa `skipped` döner. Yanıt:
  ```json
  {"mode": "outdated", "candidates": 30, "evaluated": 29,
   "errors": [{"job_id": "indeed_ab12cd34ef56", "error": "..."}],
   "apply": ["linkedin_0a1b2c3d4e5f"], "remaining_outdated": 41}
  ```
  Kilitliyken: `{"mode": "outdated", "skipped": "Başka bir değerlendirme sürüyor", "evaluated": 0, "remaining_outdated": 71}`.
- `GET /api/jobs/eval-stats` (activity/today'e eklenmedi; ayrı uç): açık ilanlar (status skipped/applied değil):
  `{"outdated_evals": 71, "evaluated": 12, "unevaluated": 300, "evaluating": false}`. `evaluating`: bu kullanıcı
  için süren toplu değerlendirme var mı (Durdur düğmesi için). `outdated_evals` eski yöntemle puanlanmış,
  ön süzgeç kayıtları sayılmaz; `unevaluated` kararı olmayanlar (eşik altı dahil).
- **Yalın değerlendirme (2026-12-09):** puanlama kuralları aynı, istek biçimi değişti.
  - Sistem metni SABİT: güvenlik kuralları + Arama Profili + Hayat Belgesinin TAMAMI (bütün belgeler, id sırasıyla;
    30 000 karakteri aşarsa ilk belgeler, sığmayan ilk belge sınırda kesilir) + görev. İlana göre değişmez; aynı
    kullanıcının ardışık değerlendirmelerinde birebir aynıdır (sağlayıcının istem önbelleği). İlana özgü her şey
    kullanıcı mesajında. Diğer görevler (cv, cover_letter...) eskisi gibi ilgili parçaları arar.
  - Toplu: bir çağrıda en çok 5 ilan, şema `{"results": [{"job_id", "breakdown", "notes", "profile_conflict", ...}]}`;
    her sonuç tekli ile aynı temizleme/karar kodundan geçer. Eksik, yanlış `job_id`'li ya da bozuk sonuç gelen ilan
    (ya da toplu çağrı hatası) tek başına yeniden değerlendirilir. Grupta tek ilan kaldıysa tekli şema.
    `POST /api/jobs/evaluate` (bekleyen ve `outdated`) ve arama çalışmaları bunu kullanır; yanıtlara `calls`
    (yapay zeka çağrısı sayısı) eklendi. `POST /api/jobs/{id}/evaluate` tek ilan, aynı sabit sistem metni.
  - İlan metni en çok 6000 karakter; uzun ilanda gereksinim/nitelik satırları önce gelir, şirket tanıtımı ve yan
    haklar sondan kırpılır. Düşünme seviyesi değişmedi. Kullanım sınırında kalan ilanlar sonraki çalışmaya kalır.
  - Log'a yalnız sayılar yazılır: ilan sayısı, sistem ve mesaj karakter sayısı.
- MCP `search_jobs` aracına `sort: "" | "fit"` eklendi; `get_job`/`evaluate_job` ai_eval'i aynen döner.
Sağlayıcı atanmamışsa 409, sağlayıcı hatasında 502. Routing anahtarlarına `validate`
eklenmiştir. İlan özetinde `ats.signals` (bilgi amaçlı işaretler) vardır;
`ats.knockouts` artık boş döner.

## İlanlar ve kaynaklar (`sources` + mevcut)

| Yöntem | Yol | Açıklama |
|---|---|---|
| GET | `/api/jobs` | mevcut; ek filtre `decision` (apply/maybe/skip), `sort=fit` uyum puanı sırası |
| POST | `/api/jobs/manual` | `{"url"?, "text"?, "title"?, "company"?, "location"?}`: kullanıcının bulduğu ilanı ekler; URL verilirse sayfayı okur, metin verilirse onu kullanır; puanlayıp `{"id"}` döner |
| GET/PATCH | `/api/jobs/{id}` | mevcut. GET yanıtında `ats` ham alanları (`base`, `tailored`, `lang`) korur ve listedeki özet alanlarını (`base_score`, `score`, `signals`, `knockouts`, `flags`, `matched`, `missing`) aynı adlarla ekler, istemci liste ve detayı tek biçimde okuyabilir. `description` detayda tam, listede ilk 400 karakterdir |
| POST | `/api/jobs/collect` | mevcut, girişli kaynaklar dahil |
| GET | `/api/jobs/sources` | kaynak listesi ve durumu (oturum var mı) |
| PUT | `/api/jobs/sources/{id}` | aç/kapat, sorgular |
| GET | `/api/alerts` | önerilen ve aktif iş alarmları |
| POST | `/api/alerts/{id}/approve` / `reject` | alarmı kur / reddet. Yanıt güncel alarm satırı, tek nesne: `{id, site, query, location, status, reason, last_error, created_at, updated_at}`. `approve` sitede kurmayı dener: başarılıysa `status` `active`, kurulamazsa `approved` kalır ve `last_error` dolar (`needs_login: ...`, `kurulamadı: ...` ya da kurulum kapalıysa açıklama), yani HTTP 200 olsa da `status`'a bakılmalı. `reject` `rejected` yapar. Bilinmeyen id 404, uygun olmayan durum 409 (`active` alarm reddedilemez, `rejected`/`active` olan onaylanamaz). Tutarsızlık notu: `GET /api/alerts` `{"alerts": [...]}` sarmalıyıcı döner, `GET /api/knowledge/suggestions` ise düz dizi |
| GET | `/api/companies...` | mevcut teknokent uç noktaları |

## Başvuru paketi ve canlı görünüm (`apply`, Faz 3)

| Yöntem | Yol | Açıklama |
|---|---|---|
| GET/PUT | `/api/applicant` | başvuran bilgileri `{"values": {first_name, middle_name, last_name, email, phone, city, district, postal_code, country, address, linkedin, github, portfolio, headline, current_company, university, degree, graduation_year, pronouns}, "fields": [{key,label}]}`; PUT `{"values": {...}}` (şifre/TC anahtarları 422) |
| POST | `/api/jobs/{id}/packet` | `{force?}` arka planda üretimi başlatır, hemen paketi döner (`status: generating`). Başvurulmuş ilanda 409 |
| POST | `/api/jobs/{id}/packet/cover-letter` | gövdesiz. Yalnız `cover_letter` görevini çalıştırır, ilanın mevcut (`ready\|applied`) paketine ekler, bitince paketi döner (200). Ön yazı zaten varsa yeniden üretmez. Hazır paket yok ya da sağlayıcı atanmamış: 409; kullanım sınırı (ProviderLimited): 409 (genel biçim); ilan yok: 404; `/api/ai/stop` keserse 409 `Durduruldu.` |
| GET | `/api/jobs/{id}/packet` | ilanın son paketi (yoksa 404); `status` `generating\|ready\|failed\|applied` olana kadar yokla |
| GET/PATCH | `/api/packets/{id}` | görüntüle / `{cover_letter?, answers?}` düzenle (doğrulayıcıdan geçmez; `edit_warnings` döner) |
| GET | `/api/packets/{id}/cv.pdf` | ilana özel tek sayfa CV |
| POST | `/api/packets/{id}/applied` | kullanıcı başvurduğunu bildirir (otomatik algılama da var) |
| GET | `/api/live/sites` | `[{"site":"linkedin","label":"LinkedIn","login_url":"https://www.linkedin.com/login","cookie_urls":["https://www.linkedin.com"],"remote_login":true,"note":""}, ...]` (linkedin, indeed, kariyernet, youthall, secretcv). Ek alanlar (Faz B1): `server_reachable` (indeed false), `phone_collect` (indeed true), `check`: `"server"` (sunucu tarayıcısı kontrol eder: linkedin `/feed`, youthall `/tr/youth/applications/`) \| `"phone"` (yalnız telefon: indeed) \| `"none"` (robots.txt'e uyan güvenilir kontrol adresi yok: kariyernet, secretcv). `remote_login:false` ise sunucu tarayıcısından giriş desteklenmez ve `note` nedenini söyler (indeed: güvenlik kontrolü, ilanlar iş alarmı e-postalarından gelir, başvuru telefondan); diğer sitelerde `remote_login:true`, `note:""`. Kaynak: `backend/app/live/sites.py` |
| POST | `/api/live/cookies` | `{"site","cookies":[{"name","value","url"}],"user_agent"?}` → `{"ok":true,"site","added":N,"rejected":M,"logged_in":true\|false\|null,"reason":"verified\|not_logged_in\|blocked\|no_check\|error"}` (`blocked`: site 403 verdi ya da başlıkta Cloudflare/"Security Check"/"Bir dakika" var, `logged_in` null; `no_check`: sitenin kontrol adresi yok; kontrol başarısızsa `error`; Playwright hatası/zaman aşımı/5xx'te bir kez yeniden denenir). Açık `kind=login` oturumları işlemden önce otomatik kapatılır; açık bir başvuru (`kind=apply`) oturumu varsa 409 `Açık bir başvuru oturumu var`. Yerel WebView çerezleri kalıcı tarayıcı profiline `add_cookies` ile eklenir. `url` (https) sitenin `cookie_urls` listesindeki bir adres olmalı, aksi çerez reddedilir. Bilinmeyen site / boş liste / hiç geçerli çerez yok: 400. Tarayıcı meşgul: 409 `Tarayıcı şu an meşgul, birazdan tekrar dene`. `logged_in`: oturum sayfası giriş sayfasına yönlenirse false, kontrol edilemezse null (`check` "server" olmayan sitelerde null/`no_check`). Sonuç kullanıcı DB'sine `last_check` olarak yazılır. Değerler loglanmaz/dönmez/DB'ye yazılmaz. |
| GET | `/api/live/sites/status` | Tarayıcı açmaz. `[{"site","cookies_present":bool,"last_check":{"at","logged_in":true\|false\|null,"reason"}\|null}]` (5 site, `/sites` sırasıyla). `cookies_present`: bu kullanıcı o site için çerez aktardı ya da son kontrol girişliydi. |
| POST | `/api/live/sites/{site}/check` | `{"site","logged_in":true\|false\|null,"reason":"verified\|not_logged_in\|blocked\|no_check\|error"}`; sunucu tarayıcısıyla kontrol, geçici hatada bir kez yeniden dener, sonucu `last_check` olarak saklar. `check:"none"` → 200 `no_check`. `check:"phone"` / `server_reachable:false` (indeed) → 409 + Türkçe açıklama. Bilinmeyen site 404, tarayıcı meşgul 409. |
| GET | `/api/jobs/phone-sources` | `[{"site":"indeed","urls":["https://tr.indeed.com/jobs?q=...&sort=date&l=..."],"max_per_url":30}]`; kullanıcının `indeed` kaynak ayarındaki sorgu x şehirlerden (en fazla 30 adres). Sorgu yoksa `[]`. |
| POST | `/api/jobs/ingest` | `{"site":"indeed","jobs":[{"external_id","title","company"?,"location"?,"url","description"?,"posted_at"?}]}` → `{"received","created","updated","skipped"}`. Site bilinen ve `phone_collect:true` olmalı (aksi 400); en fazla 200 ilan, alan uzunluk sınırları aşılırsa 422. `url` https ve sitenin alan adında olmalı, değilse (boş başlık, aynı istekte tekrar eden `external_id` de) `skipped`. Kayıt kaynağı `indeed_phone`, kullanıcının DB'si, ATS puanlama hattı; aynı `external_id` günceller (kullanıcı alanları korunur). |

Paket biçimi: `{id, job_id, status, lang, cv_path, cv_url, cv, cv_info, cover_letter, answers: [{key, question, answer, source: life_doc|profile|user}], removed: [{section, text, reasons}], warnings[], edit_warnings[], company_duplicate[], company, title, apply_url, error, user_edited, created_at, applied_at}`.
Canlı oturumda sayfa yeni pencere/sekme açarsa (ör. "Google ile giriş") ekran akışı ve girdiler ona geçer, kapanınca önceki sayfaya dönülür. Sunucu günlüklerinde WebSocket `?token=` değeri `token=***` olarak maskelenir.

Canlı oturum yöneticisi kalktı. `/api/live/cookies` açık oturumları kapatmaz ve 409 `Açık bir başvuru oturumu var` dönmez.
Oturum durumları: `starting, filling, ready (son adımda durdu), needs_user, waiting_user (giriş), applied, closed, error`.
Ayar: (`live_idle_minutes` ve `live_login_idle_minutes` artık etkisiz.) Paket CV'leri `data/applications/packets/` altında; başvurulmamışlar `cv_retention_days` sonunda silinir.

## Onay kuyruğu ve outreach (`outreach`, Faz 3)

Kuyruk öğesi: `{id, type: email|linkedin_invite, status, job_id, job_title, company, to, to_addr,
contact_name, contact_title, profile_url, subject, body, attachment_name, without_note, warnings[], error,
created_at, approved_at, sent_at, reply_at}`. `status`: `draft` (onay bekler), `approved` (sırada),
`sending`, `sent`, `failed`, `replied`, `bounced`. LinkedIn notu en çok 300 karakter.

| Yöntem | Yol | Açıklama |
|---|---|---|
| GET | `/api/queue?type=email\|linkedin_invite&status=&campaign=true\|false` | varsayılan: `draft,approved,sending,failed`; `status=all` hepsi; `campaign=true` yalnız Teknokent kampanyası taslakları. Öğede `campaign: bool`, `campaign_park: slug`, `draft_source: "ai"\|"template"\|""`, `review: {ok, issues, revised} \| null` |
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

## Faz B: doldurma motoru, Easy Apply, URL kaydetme, oturum tazeleme (`backend-b`)

Hepsi kullanıcı kapsamlıdır (belirteçin sahibinin DB'si). Kod: `backend/app/apply/{fill,fill_routes,easy_apply}.py`,
`backend/app/jobs/save_url.py`, `backend/app/live/{cookies,refresh}.py`. Yeni tablolar (`saved_answers`,
`easy_apply_approvals`) kullanıcı DB'sinde ilk kullanımda oluşur, göç gerekmez.

### Doldurma

`GET /api/fill/profile` (sır yok; `full_name` türetilmiştir):
```json
{"first_name": "Deniz", "middle_name": "", "last_name": "Örnek", "cv_display_name": "", "email": "deniz@ornek.example",
 "phone": "+90 555 000 00 00", "city": "Ankara", "district": "", "postal_code": "06000", "country": "Türkiye", "address": "",
 "linkedin": "linkedin.com/in/deniz-ornek", "github": "", "portfolio": "", "headline": "", "current_company": "",
 "university": "", "degree": "", "graduation_year": "", "pronouns": "", "full_name": "Deniz Örnek"}
```

`GET /api/jobs/{job_id}/fill-context` (ilan yoksa 404; paket yoksa `packet: null`; `cv_url` CV yoksa `""`):
```json
{"job": {"id": "manual_1a2b3c4d5e6f", "title": "Backend Developer", "company": "Örnek Yazılım",
         "url": "https://jobs.example/1", "apply_url": "https://boards.greenhouse.io/x/jobs/1", "source": "manual"},
 "packet": {"id": "ab12cd34ef56", "status": "ready", "lang": "tr", "cover_letter": "Merhaba, ...",
            "answers": [{"question": "Maaş beklentiniz", "answer": "Görüşmede konuşalım."}],
            "cv_url": "/api/packets/ab12cd34ef56/cv.pdf"},
 "saved_answers": [{"id": 1, "question": "Çalışma şekli", "value": "Hibrit"}],
 "easy_apply": {"enabled": false, "remaining_today": 10, "min_interval_sec": 180}}
```

`POST /api/fill/answers` (en fazla 30 soru, fazlası 422). İstek:
```json
{"job_id": "manual_1a2b3c4d5e6f", "url": "https://boards.greenhouse.io/x/jobs/1", "lang": "tr",
 "questions": [{"key": "q1", "label": "Maaş beklentiniz nedir?", "type": "textarea", "required": true},
               {"key": "q2", "label": "Çalışma şekli", "type": "select", "required": false, "options": ["Ofis", "Hibrit", "Uzaktan"]}]}
```
Yanıt (girdi sırası korunur; `source`: `saved` | `packet` | `ai` | `none`):
```json
{"answers": [{"key": "q1", "value": "Görüşmede konuşalım.", "source": "packet"},
             {"key": "q2", "value": "Hibrit", "source": "saved"}]}
```
Sıra: kayıtlı cevap (normalize soru anahtarı) -> paket (ön yazı, birebir ya da anahtar sözcükle eşleşen soru) -> yapay zeka
`answers` görevi (tek çağrı; metin `finalize_text`'ten geçer, dayanaksız/boşalan cevap `null`) -> `none`. Seçenekli soruda değer
yalnız seçeneklerden biridir (büyük/küçük harf farkı seçeneğin kendi yazımına çevrilir), yoksa `null`. Şifre/TC benzeri sorular ve
`password`/`file` tipleri her zaman `null` ve yapay zekaya gitmez. Sağlayıcı yok ya da hata: saved/packet dışındakiler `null`, 200.

Kayıtlı cevaplar:
- `GET /api/fill/saved-answers` -> `[{"id": 1, "question": "Çalışma şekli", "value": "Hibrit"}]`
- `POST /api/fill/saved-answers {"items": [{"question", "value"}]}` (1-50 öğe; aynı normalize soru anahtarı günceller) -> `ok: true` ile birlikte
  `{"items": [{"id": 1, "question": "...", "value": "..."}], "rejected": [{"question": "Şifreniz", "reason": "sensitive"}]}`.
  `reason`: `sensitive` | `empty_question` | `bad_value` | `limit` (en fazla 500 kayıt). Hiçbiri kaydedilemediyse 422.
- `PATCH /api/fill/saved-answers/{id} {"value"}` -> öğe; `DELETE` -> `{"ok": true}`. Bilinmeyen id (başka kullanıcınınki dahil) 404.

### Gözlenen başvuru

`POST /api/applications/observed`:
```json
{"job_id": "manual_1a2b3c4d5e6f", "url": "https://boards.greenhouse.io/x/jobs/1", "company": "Örnek Yazılım",
 "title": "Backend Developer", "ats": "greenhouse", "evidence": "submit_click", "via": "in_app"}
```
`evidence`: `submit_click | form_submit | success_text | url_change`; `via`: `in_app | easy_apply`; `job_id` ya da `url` zorunlu (422).
İlan bulunamazsa `url`'den kaynağı `observed` olan bir ilan açılır. Yanıt: `{"ok": true, "application_id": 7, "duplicate": false}`;
aynı iş tekrar gelirse `{"ok": true, "application_id": 7, "duplicate": true}` ve yeni kayıt yok. İş ve paket `applied` olur (paket yoksa
boş bir paket açılır), başvuru geçmişine yazılır: `channel` = `via` değeri, `notes` = `"in_app; kanıt: submit_click; ats: greenhouse"`.

### Easy Apply

Ayarlar `GET/PUT /api/settings` içinde: `easy_apply_enabled` (false), `easy_apply_daily_limit` (10, PUT'ta 0-25'e sıkıştırılır),
`easy_apply_min_interval_sec` (180, PUT'ta alt sınır 60). `GET/PUT /api/settings` yanıtına salt okunur `easy_apply_remaining_today` (bugünkü kalan hak) eklenir; PUT gövdesinde gönderilirse yok sayılır. Sayaç/aralık kodla uygulanır.

`POST /api/easy-apply/approvals {"job_id"?, "url", "company"?, "title"?, "snapshot_hash"}` (hash 8-128 karakter):
```json
{"approval_id": "Xk3r0Pq9LmZ1aBcD", "expires_at": "2026-12-08T16:45:00+00:00"}
```
Süre 120 sn. Hatalar `{"detail": "..."}`: 403 mod kapalı; 409 bu ilana ya da aynı firmaya (`company_history`, hukuki ek farkı yok sayılır)
önceden başvuruldu; 429 `{"detail": "...", "retry_after": 142}` (+ `Retry-After` başlığı) günlük sınır (gece yarısına kadar saniye) ya da
önceki onaydan beri `min_interval` dolmadı. Kontrol sırası 403, 409, 429. Sayaç onay verilince düşer (`fill-context.easy_apply.remaining_today`).

`POST /api/easy-apply/approvals/{id}/result {"snapshot_hash", "ok": true, "reason"?}` -> `ok` ise
`{"ok": true, "application_id": 7, "duplicate": false}` (`observed` ile aynı yol, `via: "easy_apply"`, kanal `easy_apply`, ats `linkedin`);
`ok: false` ise `{"ok": false, "application_id": null, "duplicate": false}` kayıt yazılmaz. Tek kullanımlık: ikinci çağrı 409; hash farklıysa 409
(onay yanmaz); bilinmeyen ya da başka kullanıcının onayı 404. Sonuç, onay süresi dolduktan sonra gelse de kaydedilir (tıklama süre içindeydi).

### URL kaydetme

`POST /api/jobs/save-url {"url", "title"?, "text"?}` -> `{"job_id": "shared_0123456789ab", "created": true}`. URL normalize edilir (izleme
parametreleri atılır); aynı URL tekrar gelirse sayfa çekilmez, `created: false`. LinkedIn, Indeed, Kariyer.net, Secretcv sayfaları çekilmez,
paylaşılan `title`/`text` kullanılır. Diğer herkese açık sayfalar tek GET ile çekilir (10 sn, en çok 2 MB, en çok 3 yönlendirme, özel/yerel
adresler reddedilir) ve JSON-LD `JobPosting` ayrıştırılır (yoksa okunabilir metin). Paylaşılan başlık/metin sayfadakinin önüne geçer. Sayfa
okunamadı/çok büyükse paylaşılan başlık ya da metinle kayıt açılır; hiçbiri yoksa 422. Geçersiz şema (`javascript:`, `ftp:`) 422.
Kaynak `shared`, ATS puanlama hattına normal yoldan girer.

### Oturum tazeleme

- `POST /api/live/cookies`: `expires` gelmeyen her çereze şimdi + 365 gün eklenir.
- `POST /api/live/sites/{site}/check` yanıtı artık `cached` taşır: `{"site": "linkedin", "logged_in": true, "reason": "verified", "cached": true}`.
  Son kontrol LinkedIn için 15 dk'dan, diğerleri için 2 dk'dan yeniyse tarayıcı açılmadan o sonuç döner (`error` sonucu önbelleğe girmez).
  HTTP 429 -> `{"site": "linkedin", "logged_in": null, "reason": "rate_limited", "cached": false}`, yeniden deneme yok. `reason` değerlerine
  `rate_limited` eklendi (`cookies` yanıtında da çıkabilir).
- `GET /api/live/sites/status` öğelerine `needs_reconnect: bool` (çerez aktarılmış ya da bir zamanlar doğrulanmış ve son kontrol `not_logged_in`):
  `{"site": "linkedin", "cookies_present": true, "last_check": {"at": "...", "logged_in": false, "reason": "not_logged_in"}, "needs_reconnect": true}`.
- Günlük işi `session_refresh` (kullanıcı kapsamlı): `check: "server"` ve çerezi aktarılmış her site için günde en çok bir kez, kullanıcıya ve güne
  göre sabit rastgele bir saatte (09:00-22:00). Son 20 saatte doğrulanmış kontrolü olan ya da son 24 saatte `rate_limited` alan site atlanır;
  tarayıcı meşgulse ertelenir. Geçiş son BİLİNEN duruma göre değerlendirilir (`rate_limited`, `error`, `blocked`, `no_check` sonuçları bilinen durumu değiştirmez): doğrulanmıştan `not_logged_in`'e geçişte (her kontrol yolunda) bir kez push, `not_logged_in` tekrarlarında yok, yeniden doğrulanınca sıfırlanır: başlık "Platform bağlantısı koptu",
  gövde "{label} bağlantısı koptu. Platformlar'dan yeniden bağlan.", url `/platformlar`.

## Faz C: ilan arama ve başvuru aşamaları (`backend-c`)

### İlan arama

`GET /api/jobs/lookup?url=<sayfa adresi>`: adres `normalize_url` ile (izleme parametresi, `#parça`, sondaki `/` atılır, LinkedIn/Indeed gibi bilinen sitelerde kanonik adres) kullanıcının ilanlarının `url` ve `apply_url` alanlarıyla eşleştirilir. Yalnız kullanıcının kendi ilanları aranır.

```json
{"job_id": "a1b2c3d4e5f60718"}
```

Eşleşme yoksa, adres boşsa ya da geçersizse `{"job_id": null}` (hata dönmez).

### Başvuru aşamaları

`stage`: `applied | replied | interview | offer | rejected | withdrawn`. Elle değiştirilmediyse serbest metin `status` değerinden türetilir (ilk eşleşen kural, bilinmeyen ya da boş `applied`):

| Aşama | `status` içinde geçenler |
|---|---|
| `applied` (varsayılan) | gönderildi, applied, başvuruldu, packet_ready, shortlist, not_applied, "cevap yok", "yanıt yok" |
| `withdrawn` | geri çek, withdraw, vazgeç, iptal, cancel |
| `offer` | teklif, offer, accepted, kabul, işe alın, hired |
| `interview` | mülakat, interview, görüşme, case study, teknik test, assessment |
| `rejected` | red, reddedildi, ret, reject, olumsuz, declin, elendi |
| `replied` | cevap, yanıt, reply/replied, response, geri dönüş |

`GET /api/applications` satırı (mevcut alanlar aynen, `stage` yeni; elle değişen satırda `stage_changed_at` ve `stage_note` dolu):

```json
{"id": 7, "company": "Acme", "position": "Backend", "channel": "email", "location": "Ankara",
 "applied_at": "2026-12-01", "status": "gönderildi", "notes": "", "source_ref": "kayit:ab12",
 "cv_path": "", "packet_id": null, "stage": "applied", "stage_changed_at": "", "stage_note": ""}
```

`GET /api/applications?grouped=1` her gruba `stage` ekler: gruptaki en ileri aşama (`offer` > `interview` > `replied` > `rejected` > `applied` > `withdrawn`).

`PATCH /api/applications/{id}` gövde `{"stage": "interview", "note": "Salı 14:00"}` (`note` isteğe bağlı, verilmezse eski not kalır). Yanıt: güncel satır.

```json
{"id": 7, "company": "Acme", "status": "gönderildi", "stage": "interview",
 "stage_changed_at": "2026-12-09T07:00:00+00:00", "stage_note": "Salı 14:00", "packet_id": null}
```

Geçersiz `stage` 400, kayıt yok ya da başka kullanıcının 404. Değişiklik `status` metnini bozmaz, yeni `stage_*` kolonları eski veritabanlarında kendiliğinden eklenir.

### Kaldırıldı (2026-12-10)

Kod ve uç olarak silindi (önce 410 dönüyordu, artık 404/405): `POST /api/packets/{id}/fill`, `GET /api/live/sessions`,
`GET|DELETE /api/live/{session_id}`, `POST /api/live/login`, WS `/api/live/{session_id}`. Kalanlar: `/api/live/cookies`,
`/api/live/sites`, `/api/live/sites/status`, `/api/live/sites/{site}/check`.

## Bugün özeti, otomatik paket, başvuru adresi (`backend-d`)

### `GET /api/activity/today`
`{date, provider: {label, ok, note?, resets_at?}|null, evaluated, recommended, prefiltered, packets_ready, packets_generating, applied,
pending_approvals, last_collect_at, items: [{kind, job_id?, text, at}]}`. Gün Europe/Istanbul. `provider` değerlendirmeyi
yapan sağlayıcı, atanmamışsa null. `ok` false iken `note` nedeni söyler: kullanım sınırında (`resets_at` ISO UTC dolu)
"Claude'un kullanım sınırı doldu, 13:30'da devam edecek." (saat Europe/Istanbul), bağlantı hatasında "Claude bağlantısında
sorun var.". Sağlayıcı sınırdayken `status` "error" olmaz; `GET /api/ai/providers` kayıtlarında `limited_until` (ISO UTC|null).
Sınır dolana dek zamanlanmış işler (değerlendirme, otomatik paket, outreach taslağı) sağlayıcıyı çağırmaz; elle başlatılan
yapay zeka işleri (değerlendir, paket, outreach, plan önerisi) 409 `{"detail": "Claude'un kullanım sınırı doldu, 13:30'da
yeniden açılır."}` döner. Tanınan hatalar: Claude CLI JSON (`api_error_status` 429 / `usage_limit_reached` /
`rate_limit_error`, "resets 10:30am (UTC)" metninden zaman, yoksa +1 saat), API 429 (Retry-After varsa o), OpenAI
`insufficient_quota`/`rate_limit_exceeded`, Gemini `RESOURCE_EXHAUSTED`. `evaluated`/`recommended` bugünkü YALNIZ yapay zeka değerlendirmeleri
(recommended = karar `apply`). Ön süzgeç elemeleri (ai_eval `by: "prefilter"`; eski kayıtlarda score 0 + "Bölge kısıtı:" gerekçesi) bunlara girmez, `prefiltered` sayılır ve "Ön süzgeç 3 ilanı eledi" olayı (`kind: "prefiltered"`) eklenir. `pending_approvals` onay kuyruğunda `draft` öğeler. `last_collect_at` son başarılı toplama
(ISO UTC) ya da null. `items` en yeni başta, en çok 20; `kind`: evaluated, recommended, prefiltered, packet_ready, packet_generating,
applied, approvals, collected. `text` Türkçe ve sağlayıcının etiketini kullanır ("Claude 9 ilanı değerlendirdi",
"GitLab ilanı için CV hazır"). `job_id` yalnız ilana bağlı olaylarda. Kullanıcıya özel (yalıtımlı).

### Otomatik paket (KALDIRILDI, 2026-12-09)
CV ve ön yazı yalnız kullanıcı "Başvur"/"Hazırla" deyince üretilir. Aşağıdaki eski metin yalnız tarihçedir. Ayar `auto_packet_daily_limit` (`GET/PUT /api/settings`, varsayılan 5, PUT'ta 0-20'ye sıkıştırılır, 0 kapalı). Zamanlayıcının
değerlendirme işi (15 dk) bitince: karar `apply` olan, ya da karar `skip` değilken ATS puanı `outreach_threshold` üstündeki
ve paketi olmayan ilanlar için `start_packet` çağrılır. Atlananlar: başvurulmuş/kapatılmış ilan, aynı firmaya önceki
başvuru, `cv` görevine sağlayıcı atanmamışsa ya da sağlayıcı kullanım sınırındaysa hiçbiri. Günlük sayım `activity_log` tablosundan.

### Başvuru adresi çözümü
WWR, RemoteOK, Jobgether ilanlarında `apply_url` toplama sırasında gerçek adrese çözülür (ilan başına en çok bir sayfa
isteği, 10 sn zaman aşımı, 1,5 MB sınır, 1 sn bekleme, çalışma başına en çok 25 ilan). Sıra: sayfadaki başvuru bağlantısı
(Jobgether `applyUrl`), Greenhouse/Lever/Ashby panosunda şirket + tam başlık eşleşmesi, ilan metnindeki ATS bağlantısı.
İlan nesnesinde `apply_url_source`: "" (toplayıcının verdiği), `page`, `board_match` (şirketin kendi Greenhouse/Lever/Ashby panosunda normalize tam başlık eşleşmesi; pano şirket adıyla eşleşmeli, birden çok aday ya da yalnız benzerlik varsa çözülmez), `text_link`. Not: WWR başvuru düğmesini oturumsuz kullanıcıya kilitler; çoğu WWR ilanı pano eşleşmesiyle çözülür. Çözülemezse eski değer
kalır, çözülmüş adres yeniden toplamada ezilmez. RemoteOK başlık/şirket/açıklama/konumdaki mojibake toplamada onarılır.
Mevcut kayıtlar için (sunucuda, `backend/` içinde): `uv run python -m scripts.backfill_apply_urls [--apply] [--user ID]
[--limit 30] [--delay 1.5]` (varsayılan kuru çalışma; apply_url ve mojibake onarımını raporlar/yazar, idempotent).

## Veri kalitesi (data-quality)

- Alarm ayrıştırıcısı (`app/alerts/parser.py`): bağlantı metni CTA ise ("İlanı görüntüle", "View job", "Başvur", "Detayları gör"...) başlık sayılmaz; başlık, şirket, konum ilan kartındaki metinden alınır. Başlığı bulunamayan alarm ilanı kaydedilmez.
- Kariyer.net alarm ilanları (robots.txt `/is-ilani/` yoluna izin veriyor; alınamazsa çekilmez) ilan başına tek istekle JSON-LD'den zenginleştirilir (`app/alerts/enrich.py`). Indeed'e dokunulmaz.
- Ön süzgeç (`app/jobs/prefilter.py`): "US Only", "must reside in ..." gibi açık bölge kısıtı olan yeni ilanlar yapay zekaya gitmeden `status=skipped`, `ai_eval={decision:"skip", prefilter:true, reason}` olur. Kabul edilen bölgeler `prefilter_allowed_regions` ayarından gelir (varsayılan Türkiye, Worldwide, Anywhere, Europe, EMEA). Belirsiz ilan süzülmez.

## LinkedIn yalnız telefonda, arama planı (`search-plan`, 2026-12-09)

Bu bölüm yukarıdaki eski `/api/live/cookies`, `/api/live/sites/status`, `/api/jobs/phone-sources`, `/api/jobs/ingest`
satırlarını genişletir; çakışmada bu bölüm geçerlidir.

### LinkedIn yer adları
- Arama planı yerleri LinkedIn guest aramasına İngilizce gönderilir (`search_plan.LINKEDIN_PLACES`): Avrupa->Europe, Almanya->Germany, Türkiye->Turkey vb.; tabloda olmayan ad ASCII harfe indirilir. Indeed adresleri değişmez.

### LinkedIn yalnız telefonda
- `GET /api/live/sites`: `linkedin` -> `server_reachable:false, phone_collect:true, check:"phone"`, `note` dolu.
- `POST /api/live/cookies` `site:"linkedin"`: çerez **saklanmaz**, tarayıcı açılmaz, doğrulama yapılmaz; her zaman 200
  `{"ok":true,"site":"linkedin","added":0,"stored":false,"logged_in":null,"reason":"phone_only","rejected":0}`.
  Diğer sitelerde yanıta `"stored":true` eklendi (geri kalanı aynı).
- `POST /api/live/sites/linkedin/check`: 409 (telefonda kontrol edilir). Günlük oturum tazeleme ve "bağlantı koptu"
  bildirimi LinkedIn için çalışmaz. `/sites/status` linkedin satırında `cookies_present:false, last_check:null,
  needs_reconnect:false`.
- Sunucu LinkedIn toplayıcısı (`/api/jobs/sources` `linkedin`) varsayılan kapalı; açılsa bile çalışmaz, durum
  `{"status":"phone_only"}` ve `session:"phone_only"`.
- Onay kuyruğu: LinkedIn davet taslağı üretilmez (taslak sonucunda `skipped`: "LinkedIn davetleri şimdilik kapalı ...").
  Kuyruktaki `linkedin_invite` onaylanırsa `rejected[].reason` "LinkedIn davetleri şimdilik kapalı (sunucuda LinkedIn
  oturumu yok)."; önceden onaylanmış davet gönderimde tarayıcı açılmadan `failed` + aynı `error`. Mail taslakları değişmedi.
  LinkedIn İK araması (sunucu tarayıcısı) da yapılmaz.

### `GET|PUT /api/search-plan`, `POST /api/search-plan/suggest`
Plan nesnesi (kullanıcının DB'sinde, ayar `search_plan`):
```json
{"keywords": ["backend developer", "yazılım geliştirici", "Go"],
 "places": [{"name": "İzmir", "mode": "office"}, {"name": "Türkiye", "mode": "remote"}],
 "levels": ["entry", "junior"], "posted_within_days": 7,
 "updated_at": "2026-12-09T08:40:00+00:00", "source": "user", "stale": false}
```
- `GET`: plan yoksa `{"keywords":[],"places":[],"levels":[],"posted_within_days":null,"updated_at":null,"source":null,"stale":false}`.
- `PUT` gövdesi `{keywords, places?, levels?, posted_within_days?}`; yanıt kaydedilen plan (`source:"user"`, `stale:false`).
  400 (Türkçe `detail`): anahtar kelime yok/boş, 8'den çok anahtar kelime ya da 6'dan çok yer, `mode` office|remote|any
  dışında, `levels` intern|entry|junior dışında, `posted_within_days` 1-30 dışında, yer adı boş (yalnız `remote`'ta boş olabilir).
- `suggest`: `evaluate` görevine atanmış sağlayıcı Arama Profili'nden plan üretir (katı JSON şeması; taşan listeler 8/6'ya
  kırpılır), kaydeder ve planı döner (`source:"ai"`). Sağlayıcı yok: 409 "Yapay zeka sağlayıcısı atanmamış; ...";
  Arama Profili boş: 409; sağlayıcı geçersiz yanıt/hata: 502 (eski plan bozulmaz). Yanıtta ek alan
  `suggested_sources: string[]`: planın seviyeleri (intern/entry/junior) uyan junior kaynak id'leri (`techcareer`,
  `toptalent`, `anbeankampus`); kaynaklar açılmaz, kullanıcı Platformlar'dan açar.
- Arama Profili kaydedilince (`PUT /api/profile/prompt`) plan `stale:true` olur; yeni PUT/suggest `stale:false` yapar.

### `GET /api/jobs/phone-sources` (plan varsa)
```json
[{"site": "linkedin", "max_per_url": 20,
  "detail_url_template": "https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{id}",
  "urls": ["https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search?keywords=backend%20developer&location=Izmir&f_E=2%2C3&f_TPR=r604800&start=0",
           "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search?keywords=Go&location=Turkey&f_E=2%2C3&f_WT=2&f_TPR=r604800&start=0"]},
 {"site": "indeed", "max_per_url": 30,
  "urls": ["https://tr.indeed.com/jobs?q=backend%20developer&sort=date&l=%C4%B0zmir"]}]
```
- Anahtar kelime x yer çiftleri, her kelime ve yer erken temsil edilecek sırada; site başına en çok 12 adres.
- LinkedIn: `keywords`, `location` (yer adı; Türkçe/aksanlı harfler ASCII'ye indirilir: İzmir -> Izmir, Türkiye -> Turkey, çünkü LinkedIn "İzmir"i çözemeyip ABD ilanları döndürür), `f_E` (intern=1, entry=2, junior=3; virgüllü), `f_WT=2` yalnız `remote`
  yerlerde, `f_TPR=r<gün*86400>`, `start=0`. Liste yanıtı sayfa başına 10 kart; telefon `start`'ı 10 artırarak en çok
  2 sayfa açar (`max_per_url` 20). İlan ayrıntısı `detail_url_template`'teki `{id}` ilan kimliğiyle.
- Indeed: `q`, `sort=date`, `l`, `fromage` (gün; yalnız 1, 3, 7, 14: pencereyi kapsayan en küçüğü, 14'ü aşarsa yok).
  `explvl`/`remotejob` kullanılmaz (doğrulanamadı). Uzaktan yer için `l` yer adıdır.
- **Artımlı pencere (2026-12-09):** kullanıcının son `done` arama çalışması 24 saatten yeni bittiyse pencere 1 gün
  (LinkedIn `f_TPR=r86400`, Indeed `fromage=1`); değilse planın `posted_within_days`'i. `error`/`cancelled` çalışmalar
  sayılmaz. Sunucu toplayıcıları (RSS/API) değişmedi.
- **`known_ids` (ek alan, her sitede):** `["4000000002", "4000000001"]`, kullanıcının o siteden (`<site>` ve
  `<site>_phone` kaynakları) son 30 günde ilk kez kaydettiği `external_id`'ler, yeni önce, en çok 500. Telefon bu
  ilanların ayrıntısını çekmeden atlar. Kullanıcı başına; eski uygulamalar alanı yok sayar.
- LinkedIn guest ucu `f_E` ve `f_WT` süzgeçlerini yok sayar (ölçüldü); adreste kalırlar ama seviye süzgeci sunucudadır:
  plan `levels` yalnız {intern, entry, junior} içeriyorsa başlığında senior/sr/lead/staff/principal/head of/manager/
  director/architect/vp/kıdemli/lider/müdür/yönetici/direktör geçen ilanlar (telefon toplaması ve sunucu toplayıcıları,
  bölge süzgeciyle aynı yerde) ön süzgeçle elenir: `ai_eval.by="prefilter"`, reason `Seviye: <kelime>`, etkinlikte
  `prefiltered`e sayılır. Plan yoksa/levels boşsa/mid-senior içeriyorsa hiçbir şey elenmez. "Uzman"/"Specialist" elenmez.
- Plan yoksa eski davranış (yalnız Indeed, kaynak ayarındaki sorgular).
- 2026-12-09'dan beri yalnız telefonu bekleyen bir arama çalışması varken dolu döner (bkz. "Arama çalışmaları").

### `POST /api/jobs/ingest` `site:"linkedin"`
`url` https ve `linkedin.com` alan adında olmalı; `external_id` içindeki 6+ haneli sayı ilan kimliği olur (yoksa
`skipped`). Kayıt: kaynak `linkedin_phone`, `url` ve `apply_url` `https://www.linkedin.com/jobs/view/<id>`. Tüm sitelerde
ingest artık ön süzgeci (`app/jobs/prefilter.py`) ve ATS puanlamasını uygular ve toplama olayı yazar.

### Toplama olayları
- `GET /api/activity/today` `kind:"collected"` metni kaynak başına bugünkü yeni ilan sayısı: "LinkedIn'den 12, Indeed'den 8
  ilan geldi" (sunucu toplaması + telefon ingest; etiket site adı ya da kaynak adı). Bugün sayım yoksa eski metin.
- `GET /api/live/sites/status` her öğede `last_collect: {"at","found","new"} | null` (son sunucu ya da telefon toplaması).


## Arama çalışmaları: isteğe bağlı arama, kayıtlı ilanlar önce (`search-runs`, 2026-12-09)

Arama ve yapay zeka kendiliğinden çalışmaz. Zamanlanmış işlerden kaldırılanlar: günde 3 toplama (`collect_jobs`),
15 dakikada bir değerlendirme (`evaluate_new`), otomatik paket, outreach taslak üretimi (`outreach_drafts`, yapay zeka).
Kalan zamanlanmış işler: `cv_retention`, `auto_backup`, `shared_backup`, `session_refresh`, `outreach_send` (yalnız
onaylanmış kuyruk), `outreach_inbox` (deterministik), `gmail_alerts_capture` (saatte bir, deterministik) ve
`search_schedule` (yalnız ayar açıkken arama çalışması başlatır). Yapay zeka çağıran tek zamanlanmış iş budur.

### `POST /api/search/runs` `{}`
Yeni çalışma başlatır, hemen döner (arka planda sürer). Yanıt (ve `GET /api/search/runs/latest`):
```json
{"id": 12, "trigger": "manual", "phase": "saved", "status": "running",
 "counts": {"saved_found": 14, "saved_evaluated": 14, "internet_found": 38, "internet_evaluated": 30, "recommended": 2,
            "evaluated_calls": 9},
 "evaluating": false,
 "notes": ["Gmail alarmlarından 3 yeni ilan kaydedildi."], "extra_queries": ["Mavi Bulut Go geliştirici"],
 "phone": {"status": "pending", "found": null},
 "progress": {"server": {"state": "running", "detail": ["Kariyer.net", "RemoteOK"]},
              "phone": {"state": "running", "detail": null,
                        "sites": {"linkedin": {"done": 4, "total": 12}, "indeed": null}},
              "ai": {"done": 15, "total": 72}, "collected_new": 9},
 "collected_new": 9,
 "started_at": "2026-12-09T09:00:00+00:00", "finished_at": null, "error": null}
```
- `progress` (2026-12-10, hızlı arama): canlı ilerleme. `state`: `pending` | `running` | `done` | `skipped` | `stopped`.
  `server.detail`: o an çalışan sunucu kaynaklarının adları (bitince `[]`). `phone.sites`: telefonun son
  `phone-progress` bildirimi (yoksa `null`). `ai`: bu çalışmada değerlendirmeye alınan (`total`) ve biten (`done`) ilan
  sayısı (kayıtlı + yeni). `collected_new` (üst düzeyde de): bu çalışmada yeni gelen, ön süzgeçten geçmiş, henüz
  değerlendirilmemiş ilan sayısı.
- `evaluated_calls`: çalışmada yapılan değerlendirme çağrısı sayısı (toplu çağrı 5 ilana kadar). `evaluating` yalnız
  `GET /api/search/runs/latest` yanıtında: bu kullanıcı için süren toplu değerlendirme var mı.
- `phase`: `saved` | `internet` | `done`. `status`: `running` | `waiting_phone` | `done` | `error` | `cancelled`. `trigger`: `manual` | `schedule`.
- Aşama `saved`: Gmail iş alarmları o an okunur (Gmail bilgisi ve `gmail_alerts` kaynağı açıksa; yalnız deterministik
  ayrıştırma, ilan sayfası açılmaz), işlenmemiş bildirim ipuçları Claude'a (görev `alerts`) verilir (adresi bildirimde
  birebir geçen ilan kaydedilir, diğerleri `extra_queries`'e en çok 5 sorgu), sonra eşik üstü değerlendirilmemiş kayıtlı
  ilanlar değerlendirilir (en çok 50; eşik ve ön süzgeç değerlendirme ile aynı). `saved_found` değerlendirilmeyi bekleyen
  kayıtlı ilan sayısı.
- Aşama `internet` (2026-12-10'dan beri paralel): kayıtlı aşama biter bitmez `status` `waiting_phone` olur ve AYNI
  ANDA sunucunun herkese açık kaynakları (Gmail ve telefon kaynakları hariç) arka planda toplanır: kaynaklar birbirine
  paralel, kaynak başına 90 sn bütçe (aşılırsa o ana kadarki ilanlar alınır, not "Kariyer.net süre sınırında bitmedi;
  ..."), başvuru adresi çözümü en çok 4 eşzamanlı, aynı host'a istekler arası bekleme, toplam 60 sn. Değerlendirme boru
  hattı yalnız bu aşamada yeni gelen ve değerlendirilmemiş ilanları alır: sunucu toplaması bitince ve her
  `POST /api/jobs/ingest`'ten sonra kuyruğa ekler (toplu 5'li, en çok 2 eşzamanlı çağrı, toplam en çok 50). Telefon
  bitince (phone-done, zaman aşımı) `status` `running` olur; `done` için sunucu toplaması + telefon + kuyruk bitmeli. Telefon `GET /api/jobs/phone-sources` ile LinkedIn/Indeed toplar, `POST /api/jobs/ingest` ile yollar, sonra
  `phone-done` çağırır. Telefonun son etkinliğinden (phone-sources çekmesi, `POST /api/jobs/ingest`, phone-done) itibaren 20 dakika, her durumda en çok 40 dakika içinde `phone-done` gelmezse `phone.status` `skipped` ve `notes`'a not düşülür. Çalışma `done` olduktan sonra 15 dakika içinde aynı kullanıcıdan `POST /api/jobs/ingest` gelirse (telefon site bitince yollar), ilan sayısı çalışmanın `phone.found` ve `counts.internet_found` değerine eklenir, not "Telefon geç bildirdi" olur; değerlendirme sonraki Ara'nın kayıtlı ilanlar aşamasına kalır. Sonra yeni ilanlar
  değerlendirilir (en çok 50), `phase`/`status` `done`. `internet_found` = sunucunun yeni ilanları + telefonun `found`'u.
- Değerlendirme sınırına takılan ilanlar değerlendirilmemiş kalır, sonraki çalışmaya kalır.
- Aynı kullanıcıda etkin (running/waiting_phone) çalışma varken 409 `{"detail": "Bir arama zaten sürüyor.", "run": {...}}`.
- Kullanım sınırında çalışma durur: `status` `error`, `error` "Arama durdu: Claude'un kullanım sınırı doldu, 13:30'da yeniden
  açılır." (saat Europe/Istanbul). Değerlendirme görevine sağlayıcı atanmamışsa da `error` (Türkçe yönerge). Sunucu yeniden
  başlarsa yarıda kalan çalışma `error` ile kapanır.
- Olaylar (`GET /api/activity/today` `items`, `kind` `run_saved` | `run_internet` | `run_internet_eval`): "Claude kayıtlı 14
  ilana baktı, 2'sini önerdi", "İnternette 38 yeni ilan buldu", "Claude yeni 30 ilana baktı, 1'sini önerdi" (sağlayıcı etiketiyle).

### Durdurma: `POST /api/ai/stop` `{}`
Bu kullanıcının süren toplu değerlendirmesini (`POST /api/jobs/evaluate`, `outdated` dahil) ve etkin arama çalışmasını
durdurur. O an beklenen sağlayıcı çağrısı kesilir (claude/codex/gemini CLI alt süreci sonlandırılır, API isteği iptal
edilir); sağlayıcı yeniden çağrılmaz. Yanıt `{"stopped": true, "what": ["evaluate", "search"]}` (`what` alt kümesi;
süren bir şey yoksa `{"stopped": false, "what": []}`). Arama çalışması `status: "cancelled"`, `finished_at` dolu, `counts`
o ana kadarki değerler; etkinlik `kind:"run_cancelled"` "Arama durduruldu". Durdurulan `POST /api/jobs/evaluate` isteği
200 ile o ana kadarki sayıları ve `"stopped": true` döner. Kullanıcı başına: başka kullanıcının işleri etkilenmez.
Değerlendirilmeyen ilanlar sonraki çalışmaya kalır.

### `GET /api/search/runs/latest`
Son çalışma (yukarıdaki biçim) ya da hiç çalışma yoksa `null` (200).

### `POST /api/search/runs/{id}/phone-done` `{"found": 12}`
`found` 0-10000. Güncel çalışmayı döner. Çalışma yoksa 404; telefonu beklemiyorsa (bitti, zaman aşımı, iptal, zaten bildirildi) hata değil: 200 `{"ok": true, "late": true}`.

### `POST /api/search/runs/{id}/phone-progress` `{"site": "linkedin", "done": 4, "total": 12}`
`site` `linkedin` | `indeed`, `done`/`total` 0-1000 (aksi 422). Kaydeder (`progress.phone.sites`) ve telefon zaman
aşımı sayacını tazeler. Yanıt 200 `{"ok": true}`; çalışma telefonu beklemiyorsa (bitti, atlandı, durduruldu) 200
`{"ok": true, "late": true}`; kullanıcının böyle bir çalışması yoksa 404.

### `POST /api/search/runs/{id}/collect-stop` (gövdesiz)
Toplamayı durdurur, değerlendirmeyi sürdürür ("Claude puanlasın mı?" akışı): sunucu toplayıcıları kesilir
(`progress.server.state` `stopped`), telefon beklemesi biter (`phone.status` `stopped`, not "Toplama durduruldu"),
`status` `running`; değerlendirme yalnız bu çalışmada o ana kadar toplanmış ilanlarla sürer ve bitince `done`. Sonradan
gelen ingest kaydedilir ama bu çalışmada değerlendirilmez; phone-done/phone-progress `late`. Yanıt 200
`{"ok": true, "to_evaluate": 9}`; çalışma sürmüyorsa 409 `{"detail": "Bu arama sürmüyor."}`; yoksa 404. Her şeyi
kesmek için `POST /api/ai/stop`.

### `GET /api/jobs/phone-sources` (değişti)
Yalnız `status` `waiting_phone` olan bir çalışma varken dolu döner; her öğede `"run_id": 12` bulunur, plan anahtar
kelimelerine çalışmanın `extra_queries`'i eklenir. Çalışma yokken `[]`. **Geriye uyum:** eski uygulamalar açılışta
phone-sources çağırıp boş liste aldığı için kendiliğinden toplama yapmaz; yeni uygulama `latest` `waiting_phone` iken
çağırır, toplar ve `phone-done` yollar. Zamanlanmış çalışmanın telefon aşaması uygulama açılınca tamamlanır (son telefon etkinliğinden 20 dakika, en çok 40 dakika).

### Zamanlanmış arama: ayar `search_schedule`
`GET/PUT /api/settings` içinde `{"enabled": false, "times": ["09:00"]}` (varsayılan KAPALI). Doğrulama (400): nesne, yalnız
`enabled` (bool) ve `times` (SS:DD, 00:00-23:59, en çok 3, tekrarlar atılır ve sıralanır); açıkken en az bir saat. Saatler
Europe/Istanbul. Açıkken sunucu kullanıcı başına o dakikada (günde saat başına bir kez) aynı çalışmayı başlatır; etkin
çalışma varsa atlar.

### Bildirim ipuçları
`POST /api/alerts/notifications` `{"items": [{"package": "com.linkedin.android", "app": "LinkedIn", "title": "...",
"text": "...", "posted_at": "2026-12-09T08:55:00Z"}]}` -> `{"received": 2, "created": 1, "duplicates": 1}`.
- En çok 50 öğe (fazlası 422). Sınırlar: `package` 3-200 ve Java paket adı biçimi (`com.ornek.app`), `app` 100, `title` 300,
  `text` 4000, `posted_at` 64 karakter (fazlası 422). Başlığı ve metni boş öğe saklanmaz.
- (package, title, text) karmasıyla tekrarsız (aynı bildirim aynı kayıt). Kullanıcının DB'sinde saklanır, 30 günden eskiler
  silinir. Yalnız gelen alanlar saklanır, içerik loglanmaz.
`GET /api/alerts/notifications?limit=20` (1-100) -> `{"items": [{"id", "package", "app", "title", "text", "posted_at",
"received_at", "processed_at"}]}` en yeni başta. `processed_at` null ise henüz bir aramada Claude'a verilmedi.

### `GET /api/activity/today` ek alanlar
- `saved_waiting`: eşik üstü değerlendirilmemiş kayıtlı ilan + işlenmemiş bildirim sayısı ("Kayıtlı 14 ilan var. Ara'ya
  basınca Claude bakar.").
- `last_run`: `GET /api/search/runs/latest` ile aynı biçim ya da `null`.


Sayım notu: ortak dizinden tohumlanan ilanlar (`updated_at='seed'`) kullanıcının ilk internet toplamasında "yeni" sayılır; `counts.internet_found` ve `collect_counts` bunu yansıtır.

## Toplu başvuru (`batch-backend`, 2026-12-10)

Kural metni: `docs/agents/WORKER_RULES.md` "Toplu başvuru". Kod: `backend/app/apply/batches.py` (durum geçiş tablosu
`TRANSITIONS` tek yerde), uçlar `backend/app/apply/batch_routes.py`. Tablolar kullanıcının DB'sinde (`apply_batches`,
`apply_batch_items`, idempotent göç). Kullanıcı başına tek açık parti (`running` ya da `paused`). Başka kullanıcının
partisi 404.

### `GET /api/apply/batch/suggested`
Kararı `apply`, durumu açık (skipped/applied/interview/rejected değil), başvuru adresi olan, aynı firmaya daha önce
başvurulmamış ilanlar. Puan (`ai_eval.score`) azalan, en çok 20. Aynı firmadan birden çok ilan varsa en yüksek puanlı
seçilir. `skipped` yalnız kararı `apply` olan açık ilanları nedeniyle listeler.
```json
{"items": [{"job_id": "teknokent_1a2b3c4d5e6f", "title": "Backend Developer", "company": "Örnek Yazılım", "score": 88,
            "reason": "Python ve FastAPI uyumlu", "apply_url": "https://boards.greenhouse.io/ornek/jobs/1",
            "site": "boards.greenhouse.io"}],
 "skipped": [{"job_id": "teknokent_9f8e7d6c5b4a", "reason": "Bu firmaya daha önce başvuruldu"},
             {"job_id": "kariyernet_0a1b2c3d4e5f", "reason": "Giriş isteyen site"}]}
```
Nedenler: `Zaten başvuruldu`, `Bu firmaya daha önce başvuruldu`, `Aynı firmadan başka ilan seçildi`, `Başvuru adresi yok`,
`E-postayla başvurulur`, `LinkedIn'de yalnız Easy Apply`, `Giriş isteyen site` (kariyer.net, indeed.com, youthall.com,
secretcv.com, yenibiris.com, eleman.net). POST'ta ayrıca `İlan bulunamadı`, `Uygun değil` (kararı apply değil).

### `POST /api/apply/batches` `{"job_ids": ["teknokent_1a2b3c4d5e6f", "..."]}`
Kullanıcının toplu onayı (1-20 ilan). Kayıt: onaylayan kullanıcı id'si, zaman (`created_at` = onay anı), onaylanan
ilan listesi. Sunucu süzgeci yeniden uygular; uymayanlar `skipped` ve nedenli yazılır, hiç uygun ilan yoksa 400
`{"detail": "Başvurulacak uygun ilan yok."}`. Açık parti varsa 409 `{"detail": "Süren bir toplu başvuru var. Önce onu
bitir ya da iptal et."}`. `auto_submit` onay anındaki `batch_auto_submit` ayarıdır. Yanıt `GET .../current` biçimi.
Ardından paketler (`start_packet(include_cover_letter=False)`) tembel üretilir (2026-12-10 14:05, ileri bakış 1):
pencere = `preparing|ready|filling` öğe sayısı, en çok 2. Parti oluşunca yalnız ilk iki öğenin paketi başlar; bir öğe
`submitted|skipped|needs_user|failed` olunca sıradaki `queued` öğenin paketi başlar: `queued -> preparing -> ready`
(ya da `failed`). Partide paket ön yazısız üretilir (`cover_letter: ""`, Claude çağrısı ilan başına `cv` + `answers`);
zorunlu ön yazı alanı varsa motor engeli `"Ön yazı"` olur ve telefon `POST /api/jobs/{id}/packet/cover-letter` çağırır.
Sağlayıcı sınırı (ProviderLimited) gelirse o öğe ve kalan `queued` öğeler `waiting_ai` olur (`needs_user` değil),
`reason` ve parti `message` Türkçe ("Claude'un kullanım sınırı doldu, 14:30'da devam edebilir. Kalan ilanlar
bekliyor."). Sınır kalkınca `GET .../current` üretimi kendiliğinden sürdürür.

### `GET /api/apply/batches/current`
Açık parti; yoksa son parti (bitti/iptal görülsün diye); hiç parti yoksa `null` (200).
```json
{"id": "3f9a1c2b7d4e", "created_at": "2026-12-10T09:00:00+00:00", "status": "running", "auto_submit": false,
 "message": "", "expires_at": "2026-12-11T09:00:00+00:00",
 "items": [{"job_id": "teknokent_1a2b3c4d5e6f", "title": "Backend Developer", "company": "Örnek Yazılım",
            "apply_url": "https://boards.greenhouse.io/ornek/jobs/1", "site": "boards.greenhouse.io",
            "state": "ready", "reason": "", "packet_status": "ready", "updated_at": "2026-12-10T09:01:10+00:00"}]}
```
`status`: `running | paused | done | cancelled`. Bütün öğeler `submitted|skipped|failed` olunca `done`. `paused`:
`POST /api/ai/stop` paket üretimini kesti (`preparing` öğeler `queued`, neden `Durduruldu`). `auto_submit` = onay
anındaki tercih VE şu anki ayar (ayar kapatılırsa süren parti de gönderemez). `message`, `apply_url`, `site`,
`expires_at` sözleşmeye eklenen alanlardır. `packet_status`: paket yoksa `null`.

Öğe `state`: `queued | preparing | ready | filling | needs_user | submitted | skipped | failed | waiting_ai`.
Geçiş tablosu:

| from | to |
|---|---|
| queued | preparing, waiting_ai, skipped, failed, submitted |
| waiting_ai | queued, preparing, skipped, failed, submitted |
| preparing | ready, failed, waiting_ai, queued, skipped, submitted |
| ready | filling, needs_user, skipped, failed, submitted |
| filling | ready, needs_user, skipped, failed, submitted |
| needs_user | filling, skipped, failed, submitted |
| failed | queued, skipped |
| skipped, submitted | (son) |

### `POST /api/apply/batches/{id}/items/{job_id}` `{"state": "needs_user", "reason": "Ülke · KVKK onayı"}`
Telefonun bildirdiği geçiş. Telefonun gönderebildiği durumlar: `filling`, `needs_user`, `skipped`, `failed`.
`submitted` burada 400 (gönderim yalnız `POST /api/applications/observed` ile, başvuru geçmişine kayıt düşsün diye).
Geçersiz geçiş ya da bilinmeyen durum 400 (`{"detail": "Geçersiz geçiş: skipped -> filling"}`), parti ya da öğe yoksa
404, parti kapalıysa 409. Yanıt `GET .../current` biçimi.

### `POST /api/apply/batches/{id}/cancel` (gövdesiz)
Üretimi keser, bitmemiş öğeler `skipped` (`Parti iptal edildi`), parti `cancelled`. Kapalı partide 409. Yanıt
`GET .../current` biçimi.

### Gönderim kaydı ve fill-context
- `POST /api/applications/observed` (mevcut) açık partideki ilanın öğesini `submitted` yapar (duplicate yanıtında da).
- `GET /api/jobs/{job_id}/fill-context` yeni alan `batch`: ilan açık partide, öğesi bitmemiş ve onaydan beri 24 saat
  geçmemişse `{"id": "3f9a1c2b7d4e", "approved_at": "2026-12-10T09:00:00+00:00", "auto_submit": false,
  "expires_at": "2026-12-11T09:00:00+00:00", "token": "Zk3v9QxL2mTqR8bN1cWd4A"}`, değilse `null`. Motor yalnız `batch`
  doluysa ve `auto_submit` true ise, WORKER_RULES'taki bütün koşullar sağlanınca gönderebilir.
- `token`: parti oluşturulurken partideki HER öğe için ayrı üretilen rastgele tek kullanımlık dize
  (`secrets.token_urlsafe(16)`). Öğe `submitted`, `skipped` ya da `failed` olunca (parti iptali dahil) silinir ve
  `batch` `null` döner. `GET /api/apply/batches/current` öğelerinde token DÖNMEZ.

### Ayar `batch_auto_submit`
`GET/PUT /api/settings` içinde, kullanıcı başına, varsayılan `false`. PUT'ta yalnız JSON `true|false`; başka değer 400
`{"detail": "batch_auto_submit true ya da false olmalı."}`.

### Durdurma
`POST /api/ai/stop` açık partinin paket üretimini de keser; yanıtta `what` içine `"batch"` eklenir
(`{"stopped": true, "what": ["batch"]}`). Süren `packet/cover-letter` üretimini de keser (`what` içine `"cover_letter"`).

### Ön yazı engeli (motor, `fill_result.complete.blockers`)
Zorunlu ön yazı alanı boşsa (metin alanı ya da dosya alanı) engel tek ad `"Ön yazı"`. İsteğe bağlı ön yazı alanı boş
kalır, engel sayılmaz. Telefon parti ekranında bu engelin yanında "Ön yazı yaz" gösterir: uç bitince bağlamı yeniden
alır, formu yeniden doldurur (dosya alanına ön yazı düz metin `.txt` olarak), motor yeni `complete` yollar; tamamsa ve
`auto_submit` açıksa `batch_submit` akışı sürer. Parti kartı başlamadan önce tek satır: `"13 ilan · 13 CV"`.


## Teknokent kampanyası (`campaign-backend`, 2026-12-11)

Betiklerin (`import_park`, `guess_websites`, `find_emails`, `send_batch`, `log_reply`) işi uygulamada. Mantık
`backend/app/campaign/` servislerinde; betikler aynı fonksiyonları çağırır. Firmalar ortak (shared.db + her kullanıcıya
dağıtım), e-posta/cevap/geri dönüş kullanıcıya göre. Kişiye özel değer koda gömülü değil: süzgeçler `campaign_settings`
ayarından, metin Başvuran bilgileri + Hayat Belgesi + Arama planından.

### `GET /api/campaign/parks`
Hazır site tanımları (`app/scraping/sites/*.yaml`) + uygulamadan eklenenler (`custom: true`).
```json
[{"slug": "ornek_teknokent", "name": "Örnek Teknokent", "city": "Örnekşehir", "firms": 120, "with_email": 64,
  "emailed": 12, "replied": 2, "bounced": 1, "last_scan_at": "2026-12-11T07:00:00+00:00", "custom": true}]
```
`emailed`: kuyruktan gönderilmiş ya da başvuru durumu `not_applied` olmayan; `replied`/`bounced`: kuyruk durumu, gelen
kutusu notu ya da `bounced.txt`.

### `POST /api/campaign/parks/{slug}/scan` (gövdesiz) -> 202 iş
Liste sayfası (hazır tanımda kazıma motoru, eklenen parkta genel liste okuyucu; detay sayfasının faaliyet metni
`description`'a yazılır), site tahmini, e-posta bulma. Sunucuda aynı anda tek tarama: başka tarama ya da kullanıcının kendi
taslak işi sürüyorsa 409. Park yoksa 404.

### `POST /api/campaign/scan` -> 202 iş (toplu tarama)
```json
{"slugs": ["ornek_teknokent", "baska_teknokent"]}
```
Tek iş (`kind: "scan"`) parkları SIRAYLA tarar; kilit aynen (sürüyorsa 409). Bilinmeyen slug 404, boş liste 400, en çok 30
park (fazlası 400), yinelenen slug tekilleşir. `POST /parks/{slug}/scan` aynı yolu `slugs: [slug]` ile kullanır.
Yanıt ve `GET /jobs/current` ek alanlar: `parks_total`, `parks_done`, `current_park {slug, name}` (bitince `null`),
`done/total` o parkın ilerlemesi, `result` bütün parkların toplamı, `results` her park bitince eklenir. Bir parkın hatası
işi durdurmaz (o parkın satırında `error`); bütün parklar hatalıysa `state: "error"`. Durdur biten parkları korur, iş
`cancelled` olur.
```json
{"id": "a1b2c3d4e5f6", "kind": "scan", "slug": "baska_teknokent", "state": "running", "phase": "emails",
 "done": 34, "total": 96, "parks_total": 2, "parks_done": 1,
 "current_park": {"slug": "baska_teknokent", "name": "Başka Teknokent"},
 "results": [{"slug": "ornek_teknokent", "name": "Örnek Teknokent", "found": 120, "new": 8, "with_email": 38},
             {"slug": "x_park", "name": "X Park", "found": 0, "new": 0, "with_email": 0, "error": "TimeoutError: ..."}],
 "result": {"found": 120, "new": 8, "websites": 5, "emails": 3}}
```

### `GET /api/campaign/jobs/current`, `POST /api/campaign/jobs/current/cancel`
Kullanıcının son işi (tarama ya da taslak). İş yoksa `state: "idle"`, `id: null`. Durdur çalışan işi `cancelled` yapar.
```json
{"id": "a1b2c3d4e5f6", "kind": "scan", "slug": "ornek_teknokent", "state": "running", "phase": "emails",
 "done": 7, "total": 40, "detail": "E-posta adresleri aranıyor (7/40)", "error": "",
 "started_at": "2026-12-11T07:00:00+00:00", "finished_at": null,
 "result": {"found": 120, "new": 8, "websites": 5, "emails": 3}}
```
`kind`: `scan` | `draft`. `state`: `idle|running|done|cancelled|limited|error`. Tarama `phase`: `list|websites|emails`;
taslak `phase`: `write|review`, `detail` "Claude yazıyor (3/12)" / "İnceleniyor (3/12)",
`result: {prepared, ids, revised, remaining, reason?}`.

### `POST /api/campaign/parks` (Teknokent ekle)
```json
{"name": "Örnek Teknokent", "city": "Örnekşehir", "list_url": "https://park.example.com/firmalar/",
 "detail_pattern": "/firma/", "dry_run": true}
```
`detail_pattern` isteğe bağlı (yoksa liste sayfasındaki linklerden tahmin). `dry_run: true` -> önizleme, kaydetmez:
```json
{"found": 10, "detail_pattern": "/firma/",
 "sample": [{"name": "Delta Savunma A.Ş.", "website": "https://www.delta.example.com",
             "email": "ik@delta.example.com", "detail_url": "https://park.example.com/firma/delta"}]}
```
`dry_run: false` -> 201 park nesnesi (`GET /parks` biçimi), tanım shared.db `campaign_parks`'a, oluşturan kullanıcıyla.
400 geçersiz ad/adres, 409 aynı slug, 502 liste sayfası okunamadı.

### `POST /api/campaign/prepare`
```json
{"slugs": ["ornek_teknokent"], "limit": 20, "use_template": false}
```
Süzgeç nedenleri (`skipped`, anahtarlar hep var): `no_email` geçerli adres yok, `bounced` geri dönmüş ya da bekletilen
adres, `already_emailed` daha önce yazıldı/kuyrukta var, `applied` aynı firmaya başvuruldu, `suspicious` şüpheli adres
(app/email/checks), `out_of_city` şehir dışı, `irrelevant` ilgisiz sektör (ad + sektör + faaliyet alanında anahtar kelime
yok; ad dışında bilgi yoksa elenmez). Yanıt hep 200, `mode`'a göre:

- Sağlayıcı kullanılabilir: ilk firma uçta yazılır, kalanı arka plan işinde (en çok 2 eşzamanlı çağrı). Her firma için
  ayrı `outreach` yazım çağrısı + finalize_text, sonra ayrı, bağımsız `validate` inceleme çağrısı (yazım mesajları yok;
  yalnız taslak + firma + Hayat Belgesi). Düzeltme bir kez uygulanır ve yeniden finalize_text'ten geçer.
  ```json
  {"mode": "ai", "job_id": "a1b2c3d4e5f6", "candidates": 12, "calls_estimate": 24,
   "skipped": {"no_email": 30, "bounced": 1, "already_emailed": 4, "applied": 2, "suspicious": 3,
               "out_of_city": 0, "irrelevant": 9}}
  ```
  İş ortasında sınır: yazılanlar kalır, iş `state: "limited"`, `result.remaining`, `result.reason`.
- Sağlayıcı yok, sınırda ya da ilk çağrı 429: hiçbir taslak yazılmaz.
  ```json
  {"mode": "needs_template_consent", "reason": "Claude'un kullanım sınırı doldu, 14:00'da yeniden açılır.",
   "candidates": 12, "skipped": {"no_email": 30, "...": 0},
   "template": {"subject": "Backend Developer başvurusu - Deniz Yılmaz", "body": "Merhaba Alfa ekibi,\n\n..."}}
  ```
- `use_template: true`: yapay zekasız şablon taslaklar (`draft_source: "template"`, `review: null`).
  ```json
  {"mode": "template", "prepared": 12, "ids": [41, 42], "skipped": {"no_email": 30, "...": 0}}
  ```
Taslaklar Onay kuyruğuna `type: email`, `campaign_park: <slug>`, ek: kullanıcının ana CV'si. Gönderim mevcut onay +
gönderici: günlük `daily_email_limit`, mailler arası rastgele 60-120 sn. 409: Başvuran bilgilerinde ad yok ya da kullanıcının
kampanya işi sürüyor. 404: bilinmeyen park.

### Ayar `campaign_settings` (`GET/PUT /api/settings`)
```json
{"campaign_settings": {"cities_office": ["Örnekşehir"], "allow_remote": true, "sector_filter": true,
  "extra_keywords": ["simülasyon"], "keywords": ["Backend Developer", "Python", "simülasyon"], "customized": true}}
```
Kayıt yoksa varsayılan: ofis şehirleri Arama planındaki yerinde/her biçim yerler, `allow_remote` planda uzaktan yer varsa.
`keywords` salt okunur: plan anahtar kelimeleri + Hayat Belgesi becerileri + `extra_keywords`. PUT yalnız
`cities_office` (en çok 20), `allow_remote`, `sector_filter`, `extra_keywords` (en çok 30), öğe 1-80 karakter; hatada 400.
`null` varsayılana döner.

### Gelen kutusu (mevcut `POST /api/outreach/inbox/check`)
Cevap kampanya mailiyle adresinden ya da aynı şirket alan adından (kişisel posta sağlayıcıları hariç) eşleşir: öğe
`replied`, Başvurularım'da durum "Cevap geldi" (aşama `replied`). Geri dönüş: öğe `bounced`, adres `bounced.txt`'e (betikler
de aynı dosyayı kullanır) ve bir daha önerilmez.


## Firma logosu ve `company_domain` (2026-12-11)

| Yöntem | Yol | Anlam |
|---|---|---|
| GET | `/api/logo?domain=<alan adı>` | Kimlik doğrulamalı (`Authorization: Bearer`, mobil görseli başlıkla çeker). 200: görsel baytları (`image/*`, en çok 200 KB, SVG yok), `Cache-Control: public, max-age=2592000, immutable`. 404: logo yok (`Cache-Control: public, max-age=86400`), istemci baş harf kutusu gösterir. 400: geçersiz alan adı (IP, port, yol, tek etiket) |

- Sunucu yalnız o alan adının (ve `www.` hâlinin) kendi sitesinden `<link rel=icon|apple-touch-icon>`, `/apple-touch-icon.png`,
  `/favicon.ico` çeker. Üçüncü taraf logo servisi yoktur. DNS sonucunun tamamı genel IP olmalı (özel, yerel, bağlantı-yerel,
  CGNAT, IPv6 yerel reddedilir), yönlendirme en çok 3 ve her adımda şema, alan adı ve IP yeniden denetlenir, toplam 5 sn.
- Önbellek: `DATA_DIR/logos/` (kullanıcılar arası paylaşımlı), olumlu 30 gün, olumsuz 1 gün.
- İlan yanıtlarına (`GET /api/jobs` listesi ve `GET /api/jobs/{id}`) `company_domain: string | null` eklendi. Sırayla:
  `apply_url` firmanın kendi alanıysa o (www atılır), değilse kampanya firma kaydındaki `website` (ad eşleşmesiyle). İş siteleri
  (linkedin, indeed, kariyer.net, greenhouse, lever, ashby, workable, remoteok, weworkremotely, youthall, jobgether ve benzerleri,
  `app/jobs/company_domain.py` `BOARD_DOMAINS`) firma alanı sayılmaz, `null` döner. Kariyer.net'in "firma sitesinden başvur"
  bağlantısı `apply_url` olarak kaydedildiği için aynı yoldan gelir.

## Uygulama içi asistan (`assistant-backend`, 2026-12-14)

Kullanıcının kendi sağlayıcısıyla sohbet. Yalnız kullanıcı mesaj gönderince ve mesaj başına TEK sağlayıcı çağrısı.
Görev `assistant` (`/api/ai/routing`); atanmamışsa `evaluate`'in sağlayıcısı kullanılır. Sistem metnine güvenlik
kuralları, Arama Profili, Hayat Belgesinin ilgili parçaları ve yazım kuralları girer. Sunucunun kurduğu bağlam:
seçili ilan (başlık, firma, konum, açıklamanın ilk 3000 karakteri, uyum puanı ve gerekçesi), son 15 başvuru
(firma, rol, aşama, tarih), son 10 gelen cevap ya da geri dönen mail (firma, konu, ilk 300 karakter, tarih),
arama planı özeti. E-posta adresleri maskelenir (`i***@ornek.com`); parola, TC, sır, çerez girmez.
Konuşmadan yeni mesajla birlikte son 12 mesaj gönderilir. Kullanıcı başına tph.db tabloları `assistant_threads`,
`assistant_messages`.

### `POST /api/assistant/messages`

```json
{"thread_id": null, "job_id": "manual_3f2a9c1b7d4e", "text": "Bu ilana başvurayım mı?"}
```

`thread_id` boş ya da yoksa yeni sohbet açılır (başlık: ilk mesajın ilk 60 karakteri). `job_id` isteğe bağlı;
verilmezse sohbetin bağlı ilanı kullanılır. Yanıt 200:

```json
{"thread_id": "9b1c0e5f6a7d4c3b8e2f1a0d9c8b7a6e",
 "message": {"id": 42, "role": "assistant", "text": "Evet. 1) Python ve FastAPI deneyimin ilanla örtüşüyor...",
             "created_at": "2026-12-14T07:30:00+00:00"}}
```

Hatalar (`{"detail": "Türkçe neden"}`): metin boş ya da 4000 karakterden uzun 400; bilinmeyen `thread_id` ya da
`job_id` 404; sağlayıcı atanmamış ya da kullanım sınırında 409 (mevcut biçim, sağlayıcı çağrılmaz, hiçbir şey
kaydedilmez); sağlayıcı hatası 502. Hata durumunda kullanıcı mesajı kaydedilmez, istemci yeniden gönderebilir.

### `GET /api/assistant/threads`

Son 30 sohbet, en son güncellenen önce:

```json
[{"id": "9b1c0e5f6a7d4c3b8e2f1a0d9c8b7a6e", "title": "Bu ilana başvurayım mı?",
  "job_id": "manual_3f2a9c1b7d4e", "updated_at": "2026-12-14T07:30:00+00:00"}]
```

### `GET /api/assistant/threads/{id}`

```json
{"id": "9b1c0e5f6a7d4c3b8e2f1a0d9c8b7a6e", "title": "Bu ilana başvurayım mı?", "job_id": "manual_3f2a9c1b7d4e",
 "updated_at": "2026-12-14T07:30:00+00:00",
 "messages": [{"id": 41, "role": "user", "text": "Bu ilana başvurayım mı?", "created_at": "2026-12-14T07:29:58+00:00"},
              {"id": 42, "role": "assistant", "text": "Evet. ...", "created_at": "2026-12-14T07:30:00+00:00"}]}
```

Yoksa 404.

### `DELETE /api/assistant/threads/{id}`

`{"ok": true}`; yoksa 404. Sohbet ve mesajları silinir.

### Gelen kutusu `outreach_inbox.snippet`

Yeni sütun: cevap gövdesinin ilk 300 karakteri (adresler `[e-posta]` ile değiştirilmiş). Eski kayıtlarda boş.

## Site profilleri: LinkedIn, Indeed, Kariyer.net (`profiles-backend`, 2026-12-14)

Kullanıcının bu sitelerdeki profilini Hayat Belgesinden doldurması için alan alan metin. `site`:
`linkedin` | `indeed` | `kariyernet`; başka değer 404. Yapay zeka çağrısı yalnız `POST .../prepare`'de ve
site başına TEK çağrı (görev `cv` yönlendirmesi, yeni görev yok). Doğrulama kod içidir, ek çağrı yapmaz:
Hayat Belgesinde olmayan teknoloji, sayı, ad ya da tarih içeren cümle, üslup denetiminden kalan cümle ve
yakın-yinelenen cümle düşer; firma/okul adı belgede birebir geçmeli; beceri, dil ve tarih belgede olmalı.
Düşenler `removed` listesindedir. Sınırlar kodda kesilir (sözcük sınırında):

| site | alan sınırları |
|---|---|
| linkedin | headline 220, about 2600, experiences[].description 2000, skills en fazla 50, experiences 15, education 10 |
| indeed | headline 150, summary 2000, experiences[].description 2000, skills en fazla 50 |
| kariyernet | ozet 2000, deneyimler[].aciklama 2000, yetenekler en fazla 50, yabanci_diller en fazla 10; dil hep `tr` |

Paket kullanıcı başına tph.db `site_profiles` tablosunda site başına son hazırlanan olarak saklanır.
`cv` alanı okuma anında hesaplanır: kullanıcının ana CV'si (`CV_PATH`, kullanıcı başına `profile/cv.pdf`).

### `POST /api/profiles/{site}/prepare`

Gövde isteğe bağlı: `{"lang": "tr" | "en"}` (varsayılan `tr`; kariyernet hep `tr`). Yanıt 200 (linkedin):

```json
{"site": "linkedin", "lang": "tr", "created_at": "2026-12-14T08:30:00+00:00",
 "fields": {"headline": "Backend Stajyeri, Python ve FastAPI",
            "about": "Bilgisayar mühendisliği öğrencisiyim. Örnek Yazılım'da Python ve FastAPI ile REST servisleri yazdım.",
            "experiences": [{"title": "Backend Stajyeri", "company": "Örnek Yazılım", "start": "2025-06",
                             "end": "2025-09", "description": "Python ve FastAPI ile REST servisleri yazdım."}],
            "education": [{"school": "Ankara Örnek Üniversitesi", "degree": "lisans",
                           "field": "Bilgisayar Mühendisliği", "start": "2022", "end": ""}],
            "skills": ["Python", "FastAPI", "Docker", "Git"]},
 "removed": [{"section": "about", "text": "Kubernetes ile 40 mikroservis yönettim.",
              "reasons": ["Teknoloji Hayat Belgesinde yok: Kubernetes", "Sayı Hayat Belgesinde yok: 40"]}],
 "cv": {"available": false, "url": "", "filename": "", "reason": "Önce CV oluştur."}}
```

`fields` indeed için `{headline, summary, experiences, education, skills}` (alt alanlar linkedin ile aynı),
kariyernet için:

```json
{"ozet": "Python ve FastAPI ile REST servisleri yazdım.",
 "deneyimler": [{"pozisyon": "Backend Stajyeri", "firma": "Örnek Yazılım", "baslangic": "2025-06",
                 "bitis": "2025-09", "aciklama": "REST servisleri yazdım."}],
 "egitim": [{"okul": "Ankara Örnek Üniversitesi", "derece": "lisans", "bolum": "Bilgisayar Mühendisliği",
             "baslangic": "2022", "bitis": ""}],
 "yetenekler": ["Python", "Git"],
 "yabanci_diller": [{"dil": "İngilizce", "seviye": "B2"}]}
```

CV varsa `"cv": {"available": true, "url": "/api/profiles/cv.pdf", "filename": "cv.pdf", "reason": ""}`.
Hatalar (`{"detail": "Türkçe neden"}`): bilinmeyen site 404; sağlayıcı atanmamış ya da kullanım sınırında 409
(mevcut biçim, sağlayıcı çağrılmaz, hiçbir şey kaydedilmez); sağlayıcı hatası 502.

### `GET /api/profiles/{site}`

Son hazırlanan paket, POST yanıtıyla aynı biçim (`cv` güncel). Hazırlanmamışsa ya da site bilinmiyorsa 404.
Sağlayıcı çağrılmaz.

### `DELETE /api/profiles/{site}`

`{"ok": true}`; paket yoksa ya da site bilinmiyorsa 404.

### `GET /api/profiles/cv.pdf`

Kullanıcının ana CV dosyası (`application/pdf`); yoksa 404 `{"detail": "Önce CV oluştur."}`.

## Platform oturumu: üye sayfası kanıtı (2026-12-14)

- `GET /api/live/sites` öğelerine `member_url` (string|null) ve `session_cookies` (string listesi) eklendi.
  `member_url` yalnız üyelerin görebildiği sayfadır; oturumsuz açılınca giriş sayfasına yönlendirdiği curl ile
  doğrulandı: linkedin `/feed/`, indeed `https://myjobs.indeed.com/applied`, youthall `/tr/youth/applications/`,
  toptalent `/basvurularim`. kariyernet, secretcv, techcareer, anbeankampus: `null`, uygulamadaki oturum hep
  "bilinmiyor". `session_cookies`: linkedin `["li_at"]`, diğerleri `[]`. Telefon yalnız çerez adının varlığına bakar.
- Telefon kontrolü `member_url`'i açar. "Oturum açık" yalnız: son adres üye sayfası, giriş/doğrulama yok, görünür
  giriş formu yok, sayfa yerleşti ve tanımlıysa oturum çerezi var. Adres değişimi tek başına kanıt değildir.

## Oturum kontrolü günlüğü (2026-12-14 16:05)

- `POST /api/live/check-log` `{"site","result":"logged_in|not_logged_in|blocked|unknown","reason","final_host",
  "final_path","flags":{"password","email","form","challenge","settled","cookie"}}` → `{"ok":true}`. Telefon her
  oturum kontrolünden sonra yazar. Sunucu sorgu dizesini ve parçayı yoldan, şema ve yolu alan adından atar; bayraklar
  yalnız `true|false|null`, bilinmeyen anahtar düşer. Çerez değeri, sayfa içeriği yazılmaz. Bilinmeyen site 400,
  geçersiz `result` 422. Kullanıcının kendi `tph.db`'sinde `check_log`, son 50 kayıt.
- `GET /api/live/check-log` → en yeni önce `[{"at","site","result","reason","final_host","final_path","flags"}]`,
  yalnız oturumdaki kullanıcının kayıtları.
- `reason`: `ok|no_member|timeout|challenge|http_error|other_site|redirect_login|password|login_form|not_settled|home_page|no_cookie`.
- Karar gevşetildi: "oturum açık" için son adresin üye sayfasıyla tam eşit olması aranmaz; aynı site, giriş ya da
  doğrulama adresi değil, görünür şifre alanı ve giriş formu yok, sayfa yerleşti, tanımlıysa oturum çerezi var.
  Görünür e-posta alanı tek başına "oturum yok" sayılmaz.

## Oturum işaretleri ve ara durum (2026-12-14 16:35)

- `GET /api/live/sites` öğelerine `marker_check` (nesne|null) eklendi: `{url, logged_out: [{name, selector|text}],
  logged_in: [...]}`. member_url olmayan sitede telefon `url`'i açar; text Türkçe karakterleri katlanmış küçük harftir.
  Karar: oturumlu işaret var ve oturumsuz yok → açık; tersi → yok; ikisi/hiçbiri → bilinmiyor. Yalnız kariyernet.
- `POST /api/live/check-log` isteğe bağlı `markers` (`"in:<ad>"|"out:<ad>"`, en çok 12; başka biçim düşer);
  `GET` kayıtlarında `markers` listesi. Yeni `reason`: `markers_out|markers_mixed|no_markers`.
- Yoklama her 1,5 sn ara durum yollar; zaman aşımında son ara durum karara girer. Doğrulama yalnız görünür öğeyle.
