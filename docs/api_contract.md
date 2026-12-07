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
| GET | `/api/applications` | birleşik başvuru geçmişi (içe aktarılanlar dahil) |
| POST | `/api/push/subscribe` | Web Push aboneliği kaydeder |
| GET | `/api/push/vapid-key` | açık VAPID anahtarı |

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
| GET/PUT | `/api/ai/routing` | `{"evaluate": id, "cv": id, "cover_letter": id, "answers": id, "outreach": id, "alerts": id, "enrich": id}` |
| POST | `/api/jobs/{id}/evaluate` | yapay zeka değerlendirmesi (puan, gerekçe, riskler, karar) |
| POST | `/api/jobs/evaluate` | toplu değerlendirme `{force, limit}`: `ai_eval_threshold` üstündeki ilanlar |
| GET | `/api/knowledge/enrich` | zenginleştirme işinin durumu |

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
| POST | `/api/jobs/{id}/packet` | CV + cover letter + form cevapları üretir |
| GET/PATCH | `/api/packets/{id}` | görüntüle / cover letter ve cevapları düzenle |
| GET | `/api/packets/{id}/cv.pdf` | ilana özel CV |
| POST | `/api/packets/{id}/fill` | formu sunucu tarayıcısında doldurur, son adımda durur |
| WS | `/api/live/{session_id}` | canlı görünüm: sunucu kare (JPEG) gönderir, istemci dokunma/yazma/kaydırma gönderir |
| POST | `/api/packets/{id}/applied` | kullanıcı başvurduğunu bildirir (otomatik algılama da var) |

## Onay kuyruğu (`outreach`, Faz 3)

| Yöntem | Yol | Açıklama |
|---|---|---|
| GET | `/api/queue?type=email\|linkedin_invite\|linkedin_message` | taslaklar |
| PATCH | `/api/queue/{id}` | düzenle |
| DELETE | `/api/queue/{id}` | sil |
| POST | `/api/queue/approve` | `{"ids": [...]}` onayla ve sırayla gönder (limitli, aralıklı) |
| GET | `/api/queue/progress` | gönderim ilerlemesi |
