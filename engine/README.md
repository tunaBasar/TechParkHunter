# TechParkHunter doldurma motoru (`engine/`)

Başvuru formlarını sayfanın içinden dolduran tek TypeScript paketi. Taşıyıcıdan bağımsızdır: Android uygulama içi
tarayıcıda `tphBridge` (WebMessageListener), testlerde `MemoryTransport`, Faz C'de masaüstü eklentisinin kanalı.

```
npm test          # vitest + jsdom (fixture'lar, güvenlik, Easy Apply, statik tarama, paket güncelliği)
npm run build     # dist/engine.js (IIFE, küçültülmüş) + mobile/src/features/browser/engine.generated.ts
cd ../backend && uv run python ../engine/scripts/e2e.py   # gerçek Chromium, iki port, iframe, DataTransfer
cd ../backend && uv run python ../engine/scripts/capture.py <ad> <url>   # herkese açık formu fixture olarak kaydet
```

## Mimari
| Dosya | Görev |
|---|---|
| `src/index.ts` | Giriş. Her çerçevede bir kez kurulur (`window.__tphEngine`), taşıyıcıyı seçer, `Engine.start()`. |
| `src/transport.ts` | `Transport` arayüzü, `bridgeTransport(tphBridge)`, `MemoryTransport`. |
| `src/engine.ts` | Durum makinesi: tarama, `hello`, doldurma, sorular, adımlar, Easy Apply kapısı, gönderim gözlemi. |
| `src/fields.ts` | Kapsam (dialog > en büyük form > body), alan çıkarımı (label[for], sarmalayan label, aria, legend, placeholder, yakın metin), tip, zorunluluk, seçenekler, butonlar, adım göstergesi. |
| `src/rules.ts`, `src/rules.json` | `backend/app/apply/safety.py` kelime listeleri (test eşitliği denetler), alan anahtarı kuralları, başarı metinleri. |
| `src/safe.ts` | Tıklama üreten TEK dosya: `clickNext`, `toggleChoice`, `easyApplySubmit`. Gönderim kelimeli butonu reddeder. |
| `src/dom.ts` | React/Vue uyumlu yazma (prototip value setter + input/change/blur), DataTransfer, sarı çerçeve (outline). |
| `src/answers.ts` | Normalize soru eşlemesi (kayıtlı/paket cevapları), seçenek eşleme (evet/hayır, Türkiye/Turkey). |
| `src/sha256.ts` | Saf SHA-256 ve kanonik JSON (crypto.subtle güvenli olmayan bağlamda yok). |
| `src/adapters/index.ts` | ATS adaptörleri. |

Kaynak sırası: adaptör/profil alanı -> kayıtlı cevap -> paket cevabı -> sunucu (`questions` -> `answers`). Hiçbiri yoksa
alan boş kalır, sarı çerçeve alır ve `missing`'e düşer. Şifre/TC alanları `skipped: sensitive`, pazarlama kutuları
işaretlenmez ve işaretliyse kaldırılır (`skipped: marketing`). Özel açılır listeler (react-select gibi `role=combobox`)
yazılmaz, kullanıcıya bırakılır.

## Protokol
Mesajlar JSON `{v: 1, type, ...}`. Ayrıntı: `docs/agents/WORKER_RULES.md` "Motor protokolü".
- Motor -> host: `hello`, `fill_result`, `questions`, `step`, `submit_observed`, `easy_apply_ready`,
  `easy_apply_invalidated {reason: "changed"}`, `easy_apply_result`, `error`.
- Host -> motor: `fill` (çerçeve başına bir kez yeter; sonraki adımlar/SPA değişimleri aynı yükle doldurulur),
  `answers`, `easy_apply_submit`.
- Alan anahtarları (`f12:name`) çerçeve ömrü boyunca sabittir.
- `snapshot_hash` = SHA-256(kanonik JSON `{url, steps: [{"name|etiket": değer}, ...]}`), hassas alanlar hariç.

## Adaptör ekleme
`src/adapters/index.ts` içinde bir `Adapter` yaz ve `ADAPTERS` listesine (genelden önce) ekle:
- `match(hosts, doc)`: adres, `link[rel=canonical]`, `og:url` host'ları ya da DOM işaretleri.
- `keyFor(field)`: `name`/`id`/`data-*` -> profil anahtarı (`first_name`, `email`, ...); `"-"` bilerek eşleme yok;
  `null` genel etiket eşlemesine düşer.
- İsteğe bağlı `scope(doc)` (modal kapsayıcısı) ve `autoAdvance(opts)` (ileri butonuyla kendiliğinden ilerleme).
Sonra `capture.py` ile herkese açık bir formu `fixtures/`'a kaydet (giriş isteyenler sentetik ve başlık yorumunda
`synthetic=yes ... gerçek sitede doğrulanmadı`), `test/adapters.test.ts`'e ve `scripts/e2e.py` `CASES`'e ekle.
