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

## Claude Desktop (yerel MCP)

Claude Desktop uygulamaya yerel bir MCP sunucusuyla bağlanır: stdio giriş noktası `python -m app.mcp.stdio` (betik: `techparkhunter-mcp`). Uygulamanın kullandığı yerel veritabanında, tek yerel kullanıcıyla aynı araçları çalıştırır. Uzak bağlayıcı, OAuth ve `/mcp` HTTP ucu yoktur. Claude bununla dört adımı, teknokent kampanyasını ve `app_api` üzerinden uygulamanın geri kalanını yürütür. Gönderme, form gönderme, gönderime onay ve sır yazma yetkisi yoktur.

1. Uygulamada **Claude Desktop'a bağla** düğmesine bas (`POST /api/claude-desktop/connect`). Uygulama `claude_desktop_config.json` dosyasına `techparkhunter` girdisini ekler ya da günceller. Önce yanına `claude_desktop_config.json.bak-<zaman>` yedeği alır, diğer girdilere dokunmaz. Dosya geçersiz JSON ise hiçbir şey yazmaz ve hatayı gösterir.
2. Claude Desktop'u tamamen kapatıp yeniden aç.
3. Yeni sohbette araçlar menüsünde "techparkhunter" görünür. İlk kullanımda araç izinlerini onayla.

Durum: `GET /api/claude-desktop/status` (`connected`, `config_path`, `valid`, `error`).

Yapılandırma dosyasının yeri: Linux `~/.config/Claude/`, macOS `~/Library/Application Support/Claude/`, Windows `%APPDATA%\Claude\`. Girdi komutu kurulumdaki sanal ortamın python'u (yoksa `uv run --directory <backend> python`), argümanlar `-m app.mcp.stdio`, ortamda `DATA_DIR` (uygulamanın veri dizini) ve `TPH_APP_URL` (PDF bağlantıları için yerel adres) bulunur. Elle eklemek için aynı biçim:

```json
{"mcpServers": {"techparkhunter": {"command": "/yol/backend/.venv/bin/python",
  "args": ["-m", "app.mcp.stdio"], "cwd": "/yol/backend",
  "env": {"DATA_DIR": "/home/deniz/.local/share/techparkhunter", "PYTHONPATH": "/yol/backend"}}}}
```

stdout yalnız MCP protokolüdür, günlükler stderr'e gider (Claude Desktop günlüklerinde `mcp-server-techparkhunter.log`). Elle deneme: `cd backend && uv run techparkhunter-mcp` açılıp bekler; Ctrl+C ile çık.

Durum uygulamada tutulur: Claude ilanı, puanı ve paketi her seferinde araçla okur, sohbet bağlamı taşımak zorunda kalmaz. Araçlar kısa JSON döner (kimlik ve özet).

| Adım | Araçlar |
|---|---|
| Kurulum | `get_cv`, `upload_cv` (dosya yolu, PDF), `list_life_documents`, `add_life_document` (dosya yolu, .md/.txt/.pdf), `get_applicant_info`, `update_applicant_info` |
| İlan al | `search_jobs`, `get_job` |
| ATS puanı | `get_ats` (base, potential + addable, missing, packet) |
| Puanı arttır | `get_cv_inputs` (gereksinim satırları, eklenecek beceriler, ilgili Hayat Belgesi parçaları, kurallar, CV biçimi), `save_packet_text` |
| Başvur | `prepare_apply` (başvuru adresi, paket PDF adresi, adımlar) |
| Teknokent e-postası | `list_parks`, `campaign_candidates`, `save_campaign_draft`, `list_approval_queue` |
| Uygulamanın geri kalanı | `app_endpoints` (tüm uçlar, kapalı olanlar nedeniyle), `app_endpoint_info` (parametreler, gövde şeması, bu sözleşmeden ilgili bölüm), `app_api` (çağrı) |

`app_api` isteği çalışan uygulamaya (`DATA_DIR/server.json` adresi) HTTP ile gönderir, böylece arama ve tarama gibi arka plan işleri uygulamada çalışır ve pencerede görünür. Uygulama kapalıysa arka ucu pencere açmadan başlatır (`python -m app.serve`, günlük `techparkhunter.log`). Kapalı uçlar `app/mcp/app_api.py` içindeki `POLICY` listesinde: gönderme, gönderime onay, gönderimi sürdürme, sır yazma/silme, sağlayıcı anahtarı ekleme, dışa/içe aktarma. Yeni bir uç yolunda `send`, `submit` ya da `approve` geçiyorsa kendiliğinden kapalıdır (alarm onayı hariç). Yüzde kodlu yollar reddedilir.

Taslak denetimi (`app/ai/grounding.py`, kodla): adayın kendisi hakkındaki iddialar (geçmiş ve şimdiki 1. tekil fiiller, "projem", "deneyimim") Hayat Belgesine karşı denetlenir; Hayat Belgesinde olmayan ad, teknoloji ya da sayı içeren cümle çıkarılır. Firma hakkındaki ifadeler (2. çoğul ekler "sitenizde", "yaptığınız"; gözlem fiilleri "gördüm", "inceledim") firma kaydı ve web sitesi metnine (`app/campaign/sites.py`, ana sayfanın menü dahil görünür metni, 30 gün önbellek, özel ağ adresleri reddedilir) karşı denetlenir; orada yoksa cümle silinmez, "Firma bilgisinde doğrulanamadı" uyarısı olur. Firma bilgisinde geçen bir teknolojiyi aday kendine yazarsa yine çıkarılır. Genel sektör terimleri (ERP, Ar-Ge, MES, IoT, OSB, Teknokent...) beyaz listededir. Yer adları ve hitap edilen kişi ("Yusuf Bey") iddia sayılmaz.

Kurulum araçları kullanıcının verdiği tam dosya yolunu okur (`~` olur), türü ve 5 MB sınırını uygulamadaki yüklemeyle aynı denetler. `upload_cv` sonrası ilanlar yapay zekasız yeniden puanlanır. Sağlayıcı anahtarları ve Gmail parolası gibi sırlar Claude'dan geçmez, uygulamada girilir. Claude'un gördüğü kullanım talimatı `app/mcp/tools.py` içindeki `INSTRUCTIONS` metnidir.

`save_packet_text` uygulamanın yapay zeka sağlayıcısını çağırmaz: Claude'un yazdığı CV'yi kodla denetler (Hayat Belgesi dayanağı, üslup, yineleme), desteksiz cümle ve becerileri düşürüp listeler, ATS ile puanlar, PDF üretir ve `{ats_before, ats_after, dropped, pdf_url}` döner. `save_campaign_draft` aynı denetimden geçen metni onay kuyruğuna taslak olarak koyar. Gönder düğmesine her zaman kullanıcı basar. Kullanıcı başvurduğunu söylerse Claude **Başvurdum** işaretini `app_api` ile koyabilir. Claude gönderemez ve gönderime onay veremez.

Örnek sohbet akışı:

- **"Bugünkü en uygun 5 ilan"**: Claude `search_jobs(limit=5)` çağırır, her ilan için başlık, şirket ve "ATS 54 -> 71 mümkün" satırını gösterir.
- **"Bu ilanın ATS'sini arttır"**: `get_ats` ile eksik ve eklenebilir becerileri söyler, `get_cv_inputs` ile yalnız gereken bağlamı alır, CV'yi `cv_bicimi`ne göre yazar, `save_packet_text` ile kaydeder ve "ATS 54 -> 71, eklenen: Docker, düşen 1 cümle" der.
- **"Başvuruya hazırla"**: `prepare_apply` adresi ve PDF bağlantısını verir. Kullanıcı sayfayı açar, formu doldurur, gönderir ve uygulamada Başvurdum'a basar.
- **"İzmir teknokentlerine e-posta taslağı"**: `list_parks` ile İzmir parklarının slug'larını bulur, `campaign_candidates(slugs, limit=5)` ile uygun firmaları alır, her firmaya kısa bir mail yazıp `save_campaign_draft` ile kuyruğa koyar. Gönderim uygulamada onayla olur.

## Form doldurma

Chrome/Edge eklentisi ve form doldurma motoru (`engine/`, `extension/`) 2026-12-17'de kaldırıldı. Başvuru formunu kullanıcı doldurur. Uygulama ve Claude yalnız başvuru adresini, CV PDF'ini ve ön yazıyı hazırlar.
