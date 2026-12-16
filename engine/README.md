# TechParkHunter doldurma motoru (`engine/`)

Başvuru formlarını sayfanın içinden dolduran tek TypeScript paketi. Taşıyıcıdan bağımsızdır: eklentide Port taşıyıcısı, testlerde `MemoryTransport`.
Motor hiçbir yolda gönder/kaydet düğmesine basmaz (istisna yok), gönderimi gözlemler.

```
npm test          # vitest + jsdom (fixture'lar, güvenlik, statik tarama, gönderme yok testi, paket)
npm run build     # dist/engine.js (IIFE, küçültülmüş)
node scripts/make-fixtures.mjs     # fixtures/react_select_synthetic.html (fixtures-src/react_app.tsx, gerçek react-select)
cd ../backend && uv run python ../engine/scripts/e2e.py   # gerçek Chromium, iki port, iframe, DataTransfer
cd ../backend && uv run python ../engine/scripts/capture.py <ad> <url>   # herkese açık formu fixture olarak kaydet
```

## Mimari
| Dosya | Görev |
|---|---|
| `src/index.ts` | Giriş. Her çerçevede bir kez kurulur (`window.__tphEngine`), taşıyıcıyı seçer, `Engine.start()`. |
| `src/transport.ts` | `Transport` arayüzü, `MemoryTransport`. |
| `src/engine.ts` | Durum makinesi: tarama, `hello`, doldurma, sorular, adımlar, gönderim gözlemi. |
| `src/fields.ts` | Kapsam (dialog > en büyük form > body), alan çıkarımı (label[for], sarmalayan label, aria, legend, placeholder, yakın metin), tip, zorunluluk, seçenekler, butonlar, adım göstergesi. |
| `src/rules.ts`, `src/rules.json` | `backend/app/apply/safety.py` kelime listeleri (test eşitliği denetler), alan anahtarı kuralları, başarı metinleri. |
| `src/safe.ts` | Tıklama üreten TEK dosya: `clickNext`, `toggleChoice`, açılır liste ve buton grubu yolları. Gönderim kelimeli butonu reddeder. |
| `src/dom.ts` | React/Vue uyumlu yazma (prototip value setter + input/change/blur), DataTransfer, sarı çerçeve (outline). |
| `src/answers.ts` | Normalize soru eşlemesi (kayıtlı/paket cevapları), seçenek eşleme (evet/hayır, Türkiye/Turkey). |
| `src/sha256.ts` | Saf SHA-256 ve kanonik JSON (crypto.subtle güvenli olmayan bağlamda yok). |
| `src/adapters/index.ts` | ATS adaptörleri. |
| `src/files.ts` | Başvuru dosya yolu (FileSpec -> File, accept). |

Kaynak sırası: adaptör/profil alanı -> kayıtlı cevap -> paket cevabı -> sunucu (`questions` -> `answers`). Hiçbiri yoksa
alan boş kalır, sarı çerçeve alır ve `missing`'e düşer. Şifre/TC alanları `skipped: sensitive`, pazarlama kutuları
işaretlenmez ve işaretliyse kaldırılır (`skipped: marketing`). KVKK/onay kutuları kullanıcıya bırakılır.

- Özel açılır listeler (react-select, ARIA `role=combobox` + `role=listbox/option`): `safe.openCombo` / `pickOption` /
  `closeCombo` ile açılır, seçenekler okunur, değer yalnız seçeneklerden biriyle birebir (normalize, evet/hayır,
  Türkiye/Turkey) eşleşirse seçilir; yoksa `missing` ve seçenekleriyle `questions`. Dışarıya `type: "select"`.
- Evet/Hayır buton grupları (Ashby `aria-pressed`, `role=radio`): `safe.pressChoice`, dışarıya `type: "radio"`.
- Bu tıklamalar `guardedClick` ile yapılır: tıklama sırasında doğabilecek form gönderimi pencere düzeyinde iptal edilir.
- Açık shadow root'lar taranır, izlenir (MutationObserver + olaylar); kapalılar kapsam dışı.
- Doldurma bitince odak motorun yazdığı alandaysa `blur()` (son kullanıcı girdisinden 1 sn içindeyse dokunulmaz).

## Protokol
Mesajlar JSON `{v: 1, type, ...}`. Ayrıntı: `docs/agents/WORKER_RULES.md` "Motor protokolü".
- Motor -> host: `hello`, `fill_result`, `questions`, `step`, `submit_observed`, `error`, `user_active {}`.
- `user_active {}`: kullanıcının gerçek dokunuşu/tuşu (pointerdown, touchstart, keydown; isTrusted), en çok 2 sn'de bir.
  Host bunu görünce bekleyen klavye kapatmayı iptal eder.
- Odak: motor yalnız kendi odakladığı öğeyi bırakır (blur), kullanıcı son 5 sn'de dokunmadıysa. Kullanıcının
  dokunduğu alana hiçbir geçiş yazmaz, odağını almaz; açılır liste işleri kullanıcı bir alandayken ertelenir.
- Host -> motor: `fill` (çerçeve başına bir kez yeter; sonraki adımlar/SPA değişimleri aynı yükle doldurulur),
  `answers`. Gönderim komutu yoktur: gönder düğmesine yalnız kullanıcı basar.
- `hello.open_links: [{text, href}]` (en çok 3): yalnız sayfada form yokken; metni/aria-label'ı OPEN_WORDS'e uyan (ya da yalnız "Apply now"/"Apply"/"Başvur" yazan) görünür, başka sayfaya giden http(s) `<a href>`. Motor tıklamaz; host "Başvuru sayfasını aç" gösterir.
- Alan anahtarları (`f12:name`) çerçeve ömrü boyunca sabittir.

### Form tamamlık (`complete`)
Kod: `src/complete.ts` (saf hesap). Yalnız bilgi amaçlıdır, gönderimi tetiklemez.
- Her `fill_result` ek alan taşır: `complete: {ok, blockers: string[]}`. Engeller kısa Türkçe: profil alanı adı
  ("Ülke", "Telefon"...), `"N soru"` (cevapsız zorunlu sorular), "CV dosyası", "Ön yazı" (yalnız zorunlu ön yazı metin ya da dosya alanı boşsa; isteğe bağlıysa engel değil), "KVKK onayı" /
  "Şartlar onayı" / "Onay kutusu" (işaretlenmemiş, pazarlama değil; motor onayları işaretlemez), "Doğrulama"
  (görünür reCAPTCHA kutusu/challenge, hCaptcha, Cloudflare Turnstile/ara sayfa; görünmez reCAPTCHA engel değil),
  "Giriş" (görünür şifre alanı ya da giriş adresi), "Şifre" / "TC kimlik" / "Hassas alan" (zorunlu hassas alan),
  "Dolduruluyor" (açılır liste işleri sürüyor), "Form yok".

## Adaptör ekleme
`src/adapters/index.ts` içinde bir `Adapter` yaz ve `ADAPTERS` listesine (genelden önce) ekle:
- `match(hosts, doc)`: adres, `link[rel=canonical]`, `og:url` host'ları ya da DOM işaretleri.
- `keyFor(field)`: `name`/`id`/`data-*` -> profil anahtarı (`first_name`, `email`, ...); `"-"` bilerek eşleme yok;
  `null` genel etiket eşlemesine düşer.
- İsteğe bağlı `scope(doc)` (modal kapsayıcısı) ve `autoAdvance(opts)` (ileri butonuyla kendiliğinden ilerleme).
Sonra `capture.py` ile herkese açık bir formu `fixtures/`'a kaydet (giriş isteyenler sentetik ve başlık yorumunda
`synthetic=yes ... gerçek sitede doğrulanmadı`), `test/adapters.test.ts`'e ve `scripts/e2e.py` `CASES`'e ekle.
