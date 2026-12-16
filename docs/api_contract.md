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
| — | `/api/push/devices`, `/api/push/fcm` (FCM, Android) | kaldırıldı 2026-12-16 |
| GET | `/api/push/status` | `{web_push: true}` |
| GET | `/api/notifications?since=&limit=` | bildirim kutusu `[{id, title, body, url, created_at, read_at}]`, yeniden eskiye; `since` ISO zaman (>), `limit` 1-200 (50) |
| POST | `/api/notifications/read` | `{ids: []}` -> `{updated}` |
| — | `/api/app/version` (APK) | kaldırıldı 2026-12-16 |

`send_push(title, body, url)` her çağrıda `notifications`'a yazar ve Web Push ile yollar (FCM kaldırıldı 2026-12-16). `url` uygulama içi yoldur (`/ilan/{id}`, `/canli/{id}`, `/onay`).

Ayar anahtarları (varsayılanlar): `ai_eval_threshold` (40),
`outreach_threshold` (70), `daily_invite_limit` (10), `daily_email_limit` (10),
`cv_retention_days` (30), `collect_times` (["08:30", "13:30", "19:30"]),
`search_schedule` ({"enabled": false, "times": ["09:00"]}, bkz.
"Arama çalışmaları"). `collect_times` artık zamanlayıcıda kullanılmaz (geriye uyum için okunur/yazılır).
`auto_packet_daily_limit` kaldırıldı: PUT'ta gelirse yok sayılır (400 değil), GET'te dönmez. Aynısı (kaldırıldı 2026-12-16): `easy_apply_enabled`,
`easy_apply_daily_limit`, `easy_apply_min_interval_sec`, `easy_apply_remaining_today`, `batch_auto_submit`, `phone_cv_cache`, `live_idle_minutes`.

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
  Web Push abonelikleri ve bildirimler kullanıcı başına (FCM kaldırıldı 2026-12-16).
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
| — | `/api/companies...`, `/api/scrape/...` | kaldırıldı 2026-12-16 (teknokent: `/api/campaign/*`) |

### ATS biçimi (`ats`, v2, 2026-12-16)

Her ilanın `ats` alanı (0 token, kodla hesaplanır):

```json
{"v": 2, "lang": "en",
 "base": {"score": 70, "source": "cv_pdf", "matched": ["java"], "matched_labels": ["Java"],
          "missing_in_cv_but_in_inventory": ["docker"], "missing_entirely": ["kubernetes"],
          "signals": [], "flags": [], "...": "AtsResult alanları"},
 "potential": {"score": 93, "addable": ["docker", "kafka"], "addable_labels": ["Docker", "Apache Kafka"]},
 "missing": {"skills": ["kubernetes"], "labels": ["Kubernetes"]},
 "packet": {"score": 93, "added": ["docker", "kafka"], "added_labels": ["Docker", "Apache Kafka"],
            "still_missing": [], "still_missing_labels": [], "missing_labels": ["Kubernetes"],
            "matched": ["docker", "java", "kafka"], "lang": "en", "ai_calls": 1},
 "tailored": "base ile aynı (eski istemciler için, kullanımdan kalkacak)"}
```

- `base`: kullanıcının gerçek CV'si. `source: "cv_pdf"` (yüklediği `profile/cv.pdf` metni) ya da yoksa
  `"inventory"` (CV envanterinin tamamı).
- `potential`: kişide (envanter + Hayat Belgesi) olan, temel CV'de olmayan ve ilanın istediği beceriler eklenirse puan.
- `missing`: ilanın istediği, kişide hiç olmayan beceriler. Asla eklenmez ("Hayat Belgende yok").
- `packet`: yalnız paket üretilince; gönderilecek CV metninin puanı. `ai_calls` paket CV yazımındaki yapay zeka
  çağrısı (hedef ≤ 2, şu an 1); geri dönük puanlanan eski paketlerde `null`.
- `ats_score` = `packet.score` varsa o, yoksa `base.score`. Yeniden toplama `packet`'i korur.
- İlan özetine (liste ve detay `ats`) eklenenler: `base_source`, `potential_score`, `addable`, `packet_score`,
  `added`; `score` = `ats_score`, `missing` = `missing.labels`. MCP `get_job`/`search_jobs` aynı alanları döner.
- Geri dönük: sunucu açılışında `ats.v != 2` olan ilanlar ve puansız hazır paketler yapay zekasız yeniden
  hesaplanır (idempotent). Elle: `uv run python -m scripts.rescore_ats [--apply] [--force] [--user N]`.
- İlan ayrıştırma: satır içi "Nice to have: X, Y" / "Preferred: …" / "Tercihen: …" tercih sayılır.

### Mevcut CV (`/api/cv`, 2026-12-16)

ATS temel puanı (`ats.base`, `source: "cv_pdf"`) kullanıcının yüklediği CV.pdf'ten hesaplanır; CV yoksa
`source: "inventory"`. Dosya kullanıcı dizinine yazılır (`users/<id>/profile/cv.pdf`, bilgi `cv.json`).

- `GET /api/cv` -> `{present, filename, uploaded_at, text_chars, skills: [etiket]}` (yoksa `present: false`,
  `filename/uploaded_at: null`, `text_chars: 0`, `skills: []`).
- `POST /api/cv` multipart `file`: yalnız `application/pdf`, `%PDF` imzası, en çok 5 MB, metni çıkarılabilir
  olmalı. Aksi halde 400, `detail` Türkçe neden ("Yalnızca PDF dosyası yüklenebilir.", "Dosya geçerli bir PDF
  değil.", "Dosya 5 MB'tan büyük olamaz.", "PDF'ten metin çıkarılamadı..."). Başarıda `GET` gövdesi + `rescored: n`.
- `GET /api/cv/file` -> PDF (yoksa 404).
- `DELETE /api/cv` -> `GET` gövdesi + `rescored: n` (yoksa 404).
- Yükleme ve silme sonrası kullanıcının bütün ilanları yapay zekasız yeniden puanlanır (`rescore_current_user`,
  `force`, kullanıcı başına sıralı, idempotent; yanıt bitince tamamdır). Dosya adı ve metin log'a yazılmaz.
- MCP `get_ats` `base.source` döndürür.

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
| — | `/api/live/*` (siteler, çerez, oturum kontrolü, check-log), `/api/jobs/phone-sources`, `/api/jobs/ingest` | kaldırıldı 2026-12-16 |

Paket biçimi: `{id, job_id, status, lang, cv_path, cv_url, cv, cv_info, cover_letter, answers: [{key, question, answer, source: life_doc|profile|user}], removed: [{section, text, reasons}], warnings[], edit_warnings[], company_duplicate[], company, title, apply_url, error, user_edited, created_at, applied_at}`.
Canlı oturumda sayfa yeni pencere/sekme açarsa (ör. "Google ile giriş") ekran akışı ve girdiler ona geçer, kapanınca önceki sayfaya dönülür. Sunucu günlüklerinde WebSocket `?token=` değeri `token=***` olarak maskelenir.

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

## Faz B: doldurma motoru, URL kaydetme (`backend-b`)

Hepsi kullanıcı kapsamlıdır (belirteçin sahibinin DB'si). Kod: `backend/app/apply/{fill,fill_routes}.py`,
`backend/app/jobs/save_url.py`. Yeni tablolar (`saved_answers`,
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
`evidence`: `submit_click | form_submit | success_text | url_change`; `via`: `in_app` (`easy_apply` kaldırıldı 2026-12-16, 422); `job_id` ya da `url` zorunlu (422).
İlan bulunamazsa `url`'den kaynağı `observed` olan bir ilan açılır. Yanıt: `{"ok": true, "application_id": 7, "duplicate": false}`;
aynı iş tekrar gelirse `{"ok": true, "application_id": 7, "duplicate": true}` ve yeni kayıt yok. İş ve paket `applied` olur (paket yoksa
boş bir paket açılır), başvuru geçmişine yazılır: `channel` = `via` değeri, `notes` = `"in_app; kanıt: submit_click; ats: greenhouse"`.

### Easy Apply

kaldırıldı 2026-12-16 (`/api/easy-apply/*`, ayarlar, `fill-context.easy_apply`). Gönder düğmesine her zaman kullanıcı basar.

### URL kaydetme

`POST /api/jobs/save-url {"url", "title"?, "text"?}` -> `{"job_id": "shared_0123456789ab", "created": true}`. URL normalize edilir (izleme
parametreleri atılır); aynı URL tekrar gelirse sayfa çekilmez, `created: false`. LinkedIn, Indeed, Kariyer.net, Secretcv sayfaları çekilmez,
paylaşılan `title`/`text` kullanılır. Diğer herkese açık sayfalar tek GET ile çekilir (10 sn, en çok 2 MB, en çok 3 yönlendirme, özel/yerel
adresler reddedilir) ve JSON-LD `JobPosting` ayrıştırılır (yoksa okunabilir metin). Paylaşılan başlık/metin sayfadakinin önüne geçer. Sayfa
okunamadı/çok büyükse paylaşılan başlık ya da metinle kayıt açılır; hiçbiri yoksa 422. Geçersiz şema (`javascript:`, `ftp:`) 422.
Kaynak `shared`, ATS puanlama hattına normal yoldan girer.

### Oturum tazeleme

kaldırıldı 2026-12-16 (`session_refresh` işi ve `/api/live/*`).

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
`GET|DELETE /api/live/{session_id}`, `POST /api/live/login`, WS `/api/live/{session_id}`. Kalan `/api/live/*` uçları da kaldırıldı 2026-12-16.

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

## Arama planı (`search-plan`, 2026-12-09)

LinkedIn yalnız telefonda / `/api/live/*` / telefon adresleri: kaldırıldı 2026-12-16. Sunucu LinkedIn toplayıcısı çalışmaz (`phone_only`).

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

### `GET /api/jobs/phone-sources`, `POST /api/jobs/ingest`

kaldırıldı 2026-12-16.

### Toplama olayları
- `GET /api/activity/today` `kind:"collected"` metni kaynak başına bugünkü yeni ilan sayısı: "LinkedIn'den 12, Indeed'den 8
  ilan geldi" (sunucu toplaması; etiket site adı ya da kaynak adı). Bugün sayım yoksa eski metin.


## Arama çalışmaları: isteğe bağlı arama, kayıtlı ilanlar önce (`search-runs`, 2026-12-09)

Arama ve yapay zeka kendiliğinden çalışmaz. Zamanlanmış işlerden kaldırılanlar: günde 3 toplama (`collect_jobs`),
15 dakikada bir değerlendirme (`evaluate_new`), otomatik paket, outreach taslak üretimi (`outreach_drafts`, yapay zeka).
Kalan zamanlanmış işler: `cv_retention`, `auto_backup`, `shared_backup`, `outreach_send` (yalnız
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
 "progress": {"server": {"state": "running", "detail": ["Kariyer.net", "RemoteOK"]},
              "ai": {"done": 15, "total": 72}, "collected_new": 9},
 "collected_new": 9,
 "started_at": "2026-12-09T09:00:00+00:00", "finished_at": null, "error": null}
```
- `progress` (2026-12-10, hızlı arama): canlı ilerleme. `state`: `pending` | `running` | `done` | `skipped` | `stopped`.
  `server.detail`: o an çalışan sunucu kaynaklarının adları (bitince `[]`). `phone` alanları kaldırıldı 2026-12-16. `ai`: bu çalışmada değerlendirmeye alınan (`total`) ve biten (`done`) ilan
  sayısı (kayıtlı + yeni). `collected_new` (üst düzeyde de): bu çalışmada yeni gelen, ön süzgeçten geçmiş, henüz
  değerlendirilmemiş ilan sayısı.
- `evaluated_calls`: çalışmada yapılan değerlendirme çağrısı sayısı (toplu çağrı 5 ilana kadar). `evaluating` yalnız
  `GET /api/search/runs/latest` yanıtında: bu kullanıcı için süren toplu değerlendirme var mı.
- `phase`: `saved` | `internet` | `done`. `status`: `running` | `done` | `error` | `cancelled` (`waiting_phone` kaldırıldı 2026-12-16; eski satırlar yetim sayılıp `error` ile kapanır). `trigger`: `manual` | `schedule`.
- Aşama `saved`: Gmail iş alarmları o an okunur (Gmail bilgisi ve `gmail_alerts` kaynağı açıksa; yalnız deterministik
  ayrıştırma, ilan sayfası açılmaz), işlenmemiş bildirim ipuçları Claude'a (görev `alerts`) verilir (adresi bildirimde
  birebir geçen ilan kaydedilir, diğerleri `extra_queries`'e en çok 5 sorgu), sonra eşik üstü değerlendirilmemiş kayıtlı
  ilanlar değerlendirilir (en çok 50; eşik ve ön süzgeç değerlendirme ile aynı). `saved_found` değerlendirilmeyi bekleyen
  kayıtlı ilan sayısı.
- Aşama `internet` (2026-12-10'dan beri paralel): sunucunun herkese açık kaynakları (Gmail ve telefon kaynakları hariç)
  arka planda toplanır: kaynaklar birbirine paralel, kaynak başına 90 sn bütçe (aşılırsa o ana kadarki ilanlar alınır, not
  "Kariyer.net süre sınırında bitmedi; ..."), başvuru adresi çözümü en çok 4 eşzamanlı, aynı host'a istekler arası bekleme,
  toplam 60 sn. Değerlendirme boru hattı yalnız bu aşamada yeni gelen ve değerlendirilmemiş ilanları alır (toplu 5'li, en çok
  2 eşzamanlı çağrı, toplam en çok 50). `done` için sunucu toplaması + kuyruk bitmeli. Telefon aşaması (`waiting_phone`,
  phone-sources, ingest, phone-done) kaldırıldı 2026-12-16: koşu telefonu beklemeden sonlanır. `internet_found` = sunucunun yeni ilanları.
- Değerlendirme sınırına takılan ilanlar değerlendirilmemiş kalır, sonraki çalışmaya kalır.
- Aynı kullanıcıda etkin (`running`) çalışma varken 409 `{"detail": "Bir arama zaten sürüyor.", "run": {...}}`.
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

### `POST /api/search/runs/{id}/phone-done`, `.../phone-progress`

kaldırıldı 2026-12-16.

### `POST /api/search/runs/{id}/collect-stop` (gövdesiz)
Toplamayı durdurur, değerlendirmeyi sürdürür ("Claude puanlasın mı?" akışı): sunucu toplayıcıları kesilir
(`progress.server.state` `stopped`, not "Toplama durduruldu"), `status` `running`; değerlendirme yalnız bu çalışmada o
ana kadar toplanmış ilanlarla sürer ve bitince `done`. Yanıt 200
`{"ok": true, "to_evaluate": 9}`; çalışma sürmüyorsa 409 `{"detail": "Bu arama sürmüyor."}`; yoksa 404. Her şeyi
kesmek için `POST /api/ai/stop`.

### Zamanlanmış arama: ayar `search_schedule`
`GET/PUT /api/settings` içinde `{"enabled": false, "times": ["09:00"]}` (varsayılan KAPALI). Doğrulama (400): nesne, yalnız
`enabled` (bool) ve `times` (SS:DD, 00:00-23:59, en çok 3, tekrarlar atılır ve sıralanır); açıkken en az bir saat. Saatler
Europe/Istanbul. Açıkken sunucu kullanıcı başına o dakikada (günde saat başına bir kez) aynı çalışmayı başlatır; etkin
çalışma varsa atlar.

### Bildirim ipuçları

`POST /api/alerts/notifications` (Android bildirim yakalama) kaldırıldı 2026-12-16. Kayıtlı eski bildirimler aramada işlenmeye devam eder.
`GET /api/alerts/notifications?limit=20` (1-100) -> `{"items": [{"id", "package", "app", "title", "text", "posted_at",
"received_at", "processed_at"}]}` en yeni başta. `processed_at` null ise henüz bir aramada Claude'a verilmedi.

### `GET /api/activity/today` ek alanlar
- `saved_waiting`: eşik üstü değerlendirilmemiş kayıtlı ilan + işlenmemiş bildirim sayısı ("Kayıtlı 14 ilan var. Ara'ya
  basınca Claude bakar.").
- `last_run`: `GET /api/search/runs/latest` ile aynı biçim ya da `null`.


Sayım notu: ortak dizinden tohumlanan ilanlar (`updated_at='seed'`) kullanıcının ilk internet toplamasında "yeni" sayılır; `counts.internet_found` ve `collect_counts` bunu yansıtır.

## Toplu başvuru (`batch-backend`, 2026-12-10)

kaldırıldı 2026-12-16 (`/api/apply/batch*`, `batch_auto_submit`, `fill-context.batch`). Otomatik gönderim yolu yok.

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

kaldırıldı 2026-12-16 (`/api/assistant/*`). Claude Desktop MCP bağlayıcısı yerini aldı.

### Gelen kutusu `outreach_inbox.snippet`

Yeni sütun: cevap gövdesinin ilk 300 karakteri (adresler `[e-posta]` ile değiştirilmiş). Eski kayıtlarda boş.

## Site profilleri (`profiles-backend`, 2026-12-14)

kaldırıldı 2026-12-16 (`/api/profiles/*`).

## Platform oturumu, oturum kontrolü günlüğü, oturum işaretleri (2026-12-14)

kaldırıldı 2026-12-16 (`/api/live/*`, `check-log`).
