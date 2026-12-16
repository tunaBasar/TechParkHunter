# Geliştirme notları

Kurulum ve kullanım için [README.md](../README.md). API ayrıntısı için [api_contract.md](api_contract.md).

## Make komutları

| Komut | Ne yapar |
|---|---|
| `make install` | `uv sync`, Playwright Chromium ve `web/` için `npm install` |
| `make dev` | Backend ve Expo web arayüzünü birlikte başlatır |
| `make backend` | Yalnız FastAPI, `localhost:8000` |
| `make frontend` | Yalnız Expo web, `web/` |
| `make clean` | `__pycache__`, yerel SQLite veritabanı ve taranmış JSON dosyalarını siler |

Web derleme kontrolü ve kuralları: [web/AGENTS.md](../web/AGENTS.md).

`make backend` giriş zorunluluğuyla başlar. Yerelde girişsiz denemek için `cd backend && AUTH_REQUIRED=false uv run uvicorn app.main:app --reload --port 8000`.

## Yeni teknokent sitesi ekleme

Teknokent firma listeleri YAML ayarıyla taranır, kod yazmak gerekmez.

1. `backend/app/scraping/sites/` altına `<slug>.yaml` ekle. Şablon olarak `itu_ari.yaml` dosyasını kopyala.
2. Alanlar:
   - `site`: ad, slug, `base_url`, `company_list_url`
   - `navigation`: `pagination`, `infinite_scroll` ya da `load_more` ve ilgili seçiciler
   - `selectors`: firma kartı ve `name`, `sector`, `description`, `website`, `logo` seçicileri. İsteğe bağlı `detail_page`.
   - `filters.sector_keywords`: sektör etiketleri için anahtar kelimeler
3. `GET /api/campaign/parks` yeni siteyi listeler, `POST /api/campaign/parks/<slug>/scan` taramayı başlatır.
4. `cd backend && uv run pytest -q tests/test_teknokent_configs.py` ayar dosyalarını denetler.

## Claude bağlayıcısı

Sunucu uzak bir MCP sunucusu sunar, Claude Desktop ve claude.ai buna özel bağlayıcı olarak bağlanır. Claude bununla dört adımı ve teknokent kampanyasını yürütür. Gönderme, başvurma, başvuruyu işaretleme, onaylama, sırları okuma ve limitleri değiştirme yetkisi yoktur.

1. `backend/.env` içinde `MCP_PUBLIC_URL=https://<alan>` yaz, sonda `/` olmasın. API'yi yeniden başlat.
2. Uygulamada kenar çubuğundaki **Claude Desktop'a bağla** ekranından `https://<alan>/mcp` adresini kopyala.
3. Claude Desktop'ta ya da claude.ai'de **Settings > Connectors > Add custom connector** ile adresi ekle. OAuth istemci alanlarını boş bırak.
4. Açılan izin sayfasında uygulama şifrenle giriş yap.

Bağlı istemciler aynı ekrandan iptal edilir. Erişim belirteci 1 saat, yenileme belirteci 30 gün geçerlidir.

Bağlanamıyorsa `https://<alan>/.well-known/oauth-protected-resource/mcp` adresini aç. JSON dönmeli ve `resource` alanı `MCP_PUBLIC_URL` ile `/mcp` birleşimi olmalı.

### Claude Desktop

1. Claude Desktop'ta **Settings > Connectors > Add custom connector**, adres `https://<alan>/mcp`. OAuth alanları boş.
2. Tarayıcıda açılan izin sayfasında uygulama şifrenle gir, **İzin ver**.
3. Yeni sohbette araçlar menüsünde "TechPark Hunter" görünür. İlk kullanımda araç izinlerini onayla.

Durum uygulamada tutulur: Claude ilanı, puanı ve paketi her seferinde araçla okur, sohbet bağlamı taşımak zorunda kalmaz. Araçlar kısa JSON döner (kimlik ve özet).

| Adım | Araçlar |
|---|---|
| İlan al | `search_jobs`, `get_job` |
| ATS puanı | `get_ats` (base, potential + addable, missing, packet) |
| Puanı arttır | `get_cv_inputs` (gereksinim satırları, eklenecek beceriler, ilgili Hayat Belgesi parçaları, kurallar, CV biçimi), `save_packet_text` |
| Başvur | `prepare_apply` (başvuru adresi, paket PDF adresi, adımlar) |
| Teknokent e-postası | `list_parks`, `campaign_candidates`, `save_campaign_draft`, `list_approval_queue` |

`save_packet_text` uygulamanın yapay zeka sağlayıcısını çağırmaz: Claude'un yazdığı CV'yi kodla denetler (Hayat Belgesi dayanağı, üslup, yineleme), desteksiz cümle ve becerileri düşürüp listeler, ATS ile puanlar, PDF üretir ve `{ats_before, ats_after, dropped, pdf_url}` döner. `save_campaign_draft` aynı denetimden geçen metni onay kuyruğuna taslak olarak koyar. Başvuru formunu eklenti doldurur, gönder düğmesine kullanıcı basar, ardından uygulamada **Başvurdum**'a basar. Claude başvuruyu işaretleyemez, gönderemez, onaylayamaz.

Örnek sohbet akışı:

- **"Bugünkü en uygun 5 ilan"**: Claude `search_jobs(limit=5)` çağırır, her ilan için başlık, şirket ve "ATS 54 -> 71 mümkün" satırını gösterir.
- **"Bu ilanın ATS'sini arttır"**: `get_ats` ile eksik ve eklenebilir becerileri söyler, `get_cv_inputs` ile yalnız gereken bağlamı alır, CV'yi `cv_bicimi`ne göre yazar, `save_packet_text` ile kaydeder ve "ATS 54 -> 71, eklenen: Docker, düşen 1 cümle" der.
- **"Başvuruya hazırla"**: `prepare_apply` adresi ve PDF bağlantısını verir. Kullanıcı sayfayı açar, eklentiyle doldurur, gönderir ve uygulamada Başvurdum'a basar.
- **"İzmir teknokentlerine e-posta taslağı"**: `list_parks` ile İzmir parklarının slug'larını bulur, `campaign_candidates(slugs, limit=5)` ile uygun firmaları alır, her firmaya kısa bir mail yazıp `save_campaign_draft` ile kuyruğa koyar. Gönderim uygulamada onayla olur.

## Motor ve eklenti

- Doldurma motoru: [engine/README.md](../engine/README.md). Motoru değiştirince `cd engine && npm run build` çıktısı `engine/dist/engine.js`. Eklenti derlemesi motoru `npm run engine` ile kendisi paketler.
- Eklenti: [extension/README.md](../extension/README.md). `cd extension && npm run build` çıktısı `.output/chrome-mv3`, `npm run zip` dağıtım zip'i.
