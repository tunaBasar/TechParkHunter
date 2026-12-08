# 🏗️ TechPark Hunter

Türkiye'deki teknoparklardaki şirketleri otomatik tarayan, filtreleyen ve iş başvurusu için düzenli bir "brief" hazırlayan yerel web uygulaması.

## ✨ Özellikler

- **Config-driven scraping** — Playwright tabanlı, YAML config ile sıfır kod değişikliğiyle yeni teknopark sitesi eklenebilir
- **Hata toleranslı tarama** — otomatik retry (exponential backoff), rate limiting, partial success desteği
- **Şirket listesi & filtreleme** — sektör, kaynak, başvuru durumu ve serbest metin aramasıyla filtreleme
- **Başvuru takibi** — her şirket için durum (başvurulmadı / başvuruldu / mülakat / reddedildi / kabul edildi) ve notlar
- **Başvuru Brief'i** — şirket verisi + aday profilini birleştiren markdown belge üretir (bkz. aşağıdaki not — **LLM kullanmaz**)
- **CSV / JSON export** — mevcut filtrelerle, UTF-8 destekli dışa aktarma
- **Toast bildirimleri, loading skeleton'ları, boş durum yönlendirmeleri** — cilalı, karanlık temalı arayüz

<!-- Ekran görüntüsü eklenecek -->

## 🤖 Başvuru Brief Sistemi Hakkında Önemli Not

TechPark Hunter'ın "AI" paneli **hiçbir LLM'e bağlanmaz** ve **hiçbir metin üretmez**. Bunun yerine:

1. Seçtiğiniz şirketin verisini (sektör, açıklama, iletişim bilgisi vb.) ve `backend/app/ai/profile.yaml` içindeki aday profilinizi birleştirip
2. Cowork'e (veya tercih ettiğiniz herhangi bir LLM aracına) verilecek eksiksiz bir **markdown brief** hazırlar.

Bu tasarım bilinçli bir tercihtir: yerel LLM (Ollama) her makinede çalıştırılamıyor, cloud LLM API'leri (OpenAI/Anthropic) ise gereksiz maliyet ve bağımlılık getiriyor. Bunun yerine hazırlanan brief'i kopyalayıp **Claude Cowork** (veya başka bir LLM sohbeti) içine yapıştırarak e-posta taslağını ve CV önerilerini orada, siz kontrol ederek ürettirmeniz önerilir.

> 🤝 Cowork ile bu projeyi nasıl kullanacağınız (API referansı, iletişim e-postası bulma stratejisi, örnek prompt) için **[COWORK_GUIDE.md](./COWORK_GUIDE.md)** dosyasına bakın.

## 🎯 İş İlanları, ATS Puanı ve İlana Özel CV

Ayrıntılı tasarım: [docs/automation_plan.md](./docs/automation_plan.md).

- **İlanlar** sayfası: RemoteOK ve We Work Remotely'den ilanları toplar ("İlanları topla" butonu ya da `uv run python -m scripts.collect_jobs`). Kaynaklar `backend/data/settings/job_sources.yaml` dosyasından açılıp kapatılır; LinkedIn, Indeed, Kariyer.net, Youthall ve Jobgether girişli tarayıcı profiliyle Faz 2'de gelir.
- **ATS puanı** (`backend/app/ats/`): ilandaki becerileri eş anlamlılarıyla çıkarır, zorunlu/tercih bölümlerini ayırır, CV'nin kapsamasını ölçer; İstanbul, kıdemli unvan, yüksek deneyim yılı, başka dil ve ikamet şartı gibi eleyicileri işaretler.
- **ATS Kontrol** sayfası: herhangi bir ilan metnini yapıştırıp puanı, eksikleri ve ilana özel CV'yi alırsın.
- **İlana özel CV** (`backend/app/cv/`): `backend/data/profile/cv_inventory.yaml` envanterindeki onaylı maddelerden seçim yapar, ilanın terimlerini (ör. "Go (Golang)") kullanır ve tek sayfalık ATS dostu PDF üretir. Envanterde olmayan hiçbir cümle yazılmaz. Örnek yapı: `backend/app/cv/cv_inventory.example.yaml`.

## 🚀 Kurulum

```bash
make install
```

Bu komut:
- Backend bağımlılıklarını kurar (`uv sync`)
- Playwright'ın Chromium tarayıcısını indirir
- Frontend bağımlılıklarını kurar (`npm install`)

> Ollama veya başka bir LLM kurulumuna **gerek yoktur** — proje LLM çağrısı yapmaz.

## ▶️ Kullanım

```bash
make dev
```

Bu, backend'i (`localhost:8000`) ve Expo web arayüzünü aynı anda başlatır. Terminalde yazan adresi (genelde http://localhost:8081) açın.

Sadece backend veya arayüzü ayrı ayrı çalıştırmak için:

```bash
make backend   # sadece FastAPI (localhost:8000)
make frontend  # sadece Expo web (mobile/)
```

## 🖥️ Kurulum (kendi sunucunda)

Uygulama tek kullanıcılıktır: herkes kendi sunucusuna kurar. Aşağıdaki yol ücretsizdir (Oracle Cloud Always Free).

### 1. Oracle Cloud hesabı ve VM
1. <https://www.oracle.com/cloud/free/> adresinden Always Free hesabı aç (kredi kartı doğrulama için istenir, ücret çekilmez).
2. *Compute > Instances > Create instance*: imaj **Ubuntu 22.04/24.04 (aarch64)**, shape **VM.Standard.A1.Flex** (2 OCPU, 12 GB RAM; 2026 itibarıyla Always Free sınırı bu), 100 GB boot volume. SSH anahtarını yükle.
3. Kapasite yok hatası alırsan başka availability domain dene ya da birkaç saat sonra tekrar dene.
4. *Networking > VCN > Security List > Ingress Rules*: kaynak `0.0.0.0/0`, TCP **80** ve **443** ekle.
5. VM içinde güvenlik duvarını aç: `sudo iptables -I INPUT -p tcp -m multiport --dports 80,443 -j ACCEPT && sudo netfilter-persistent save` (Ubuntu imajında iptables kuralları varsayılan olarak kapalı portlar içerir).

### Tek sunucu kurulumu (Oracle, alan adı olmadan)
Alan adı almadan tek sunucuda hem API'yi hem arayüzü (PWA) Caddy ile aynı kökenden servis edebilirsin (CORS gerekmez, Netlify şart değil; Netlify yolu aşağıda seçenek olarak durur).

1. **Adres:** sunucunun IP'sini tireli yaz: `203.0.113.10` için `203-0-113-10.sslip.io`. Caddy bu adres için Let's Encrypt sertifikasını kendisi alır. Ortak sslip.io limitine takılırsan (sertifika hatası) `203-0-113-10.nip.io` adresine geç, `DOMAIN` ve aşağıdaki adresleri güncelle.
2. **Portlar:** Oracle'da iki yerde açılmalı. (a) Konsolda VCN > Security List'e 80 ve 443 TCP giriş kuralı. (b) Ubuntu iptables:
   ```bash
   sudo iptables -I INPUT -p tcp --dport 80 -j ACCEPT
   sudo iptables -I INPUT -p tcp --dport 443 -j ACCEPT
   sudo netfilter-persistent save
   ```
3. **`backend/.env`:** `TPH_MASTER_KEY` (üret ve **yedekle**, kaybedersen sır kasası çözülemez), `AUTH_REQUIRED=true`, `ALLOWED_ORIGINS=https://<alan>`, `MCP_PUBLIC_URL=https://<alan>`. `DATA_DIR` ve `DATABASE_URL` satırlarını `.env`'e BOŞ yazma: compose `env_file` Dockerfile'daki ENV değerini boş değerle ezer, satırı hiç yazma.
4. **`deploy/.env`:** `DOMAIN=203-0-113-10.sslip.io`
5. **İlk kurulum kodu:** arayüzde şifre belirlerken istenir: `docker compose exec api cat /app/data/setup_code.txt` (`deploy/` içinde).
6. **Güncelleme:** yerel makineden, değişiklikleri commit ettikten sonra:
   ```bash
   TPH_SSH=ubuntu@IP TPH_SSH_KEY=~/.ssh/anahtar deploy/sync.sh
   ```
   Betik arayüzü derler, commit'lenmiş HEAD'i ve `dist`'i gönderir, `docker compose up -d --build` çalıştırır ve `/health` kontrol eder. `.env` ve veri dosyaları gönderilmez.
7. **Yedekleme:** Docker volume'ları (`docker volume ls`, bkz. bölüm 12) ve uygulamadan *Dışa aktar*. `TPH_MASTER_KEY` ayrıca saklanmalı.
8. **Not:** Oracle uzun süre boşta kalan Always Free sunucuları geri alabilir. Sunucuyu düzenli kullan ya da CPU/ağ etkinliğini düşük tutma, yedeği sunucu dışında tut.

### 2. Alan adı
HTTPS için bir alan adı gerekir. Ücretsiz seçenek: <https://www.duckdns.org> üzerinde bir alt alan adı (`benim.duckdns.org`) oluştur ve VM'in genel IP'sine yönlendir. Kendi alan adın varsa bir `A` kaydı ekle. Caddy sertifikayı otomatik alır.

### 3. Docker kurulumu
```bash
sudo apt update && sudo apt install -y git
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER   # çıkış yapıp tekrar gir
```

### 4. Projeyi indir ve ayarla
```bash
git clone <repo-adresi> techparkhunter && cd techparkhunter
cp backend/.env.example backend/.env
python3 -c "import base64,os;print(base64.urlsafe_b64encode(os.urandom(32)).decode())"   # çıktıyı TPH_MASTER_KEY olarak yaz
nano backend/.env
```
`backend/.env` içinde:
- `TPH_MASTER_KEY`: yukarıda ürettiğin anahtar. **Yedeğini güvenli bir yerde sakla**; kaybedersen kasadaki sırlar (API anahtarları vb.) çözülemez.
- `ALLOWED_ORIGINS`: Netlify adresin (örn. `https://benim-app.netlify.app`), virgülle birden fazla yazılabilir.
- `GMAIL_ADDRESS` ve `GMAIL_APP_PASSWORD` (aşağıya bak).

Alan adını compose'a ver: `echo "DOMAIN=benim.duckdns.org" > deploy/.env`

### 5. Başlat
```bash
cd deploy
docker compose up -d --build
docker compose logs -f api
```
İlk derleme ARM'da birkaç dakika sürer (Chromium indirilir). Sonra `https://benim.duckdns.org/health` adresi `{"status":"healthy"}` dönmelidir.

### 6. İlk giriş
Arayüzü açınca ilk kez şifre belirlemeni ister (en az 8 karakter). Kurulumu başkası sahiplenmesin diye bir **kurulum kodu** da sorulur: `backend/.env` içine `TPH_SETUP_CODE=...` yazdıysan o, yazmadıysan `docker compose logs api | grep KURULUM` çıktısındaki ya da `docker compose exec api cat /app/data/setup_code.txt` ile okunan kod. Kurulum bitince dosya silinir. Şifre argon2 ile saklanır, oturum 30 gün sürer. İlk kurulumda e-posta ve ad da sorulur; bu hesap **yönetici** olur. Şifreni unutursan sunucuda yeni bir şifre özeti yaz: `docker compose exec api uv run --no-sync python -c "from argon2 import PasswordHasher as P;import sqlite3;c=sqlite3.connect('/app/data/shared.db');c.execute('update users set password_hash=? where id=1',(P().hash('YENI-SIFRE'),));c.execute('delete from auth_tokens where user_id=1');c.commit()"`.

### 6b. Arkadaş ekleme (davetle kayıt)
Uygulama davetle kayıt olunan küçük bir grup içindir; herkesin verisi (ilanlar, başvurular, Hayat Belgesi, Arama Profili, sırlar, yapay zeka anahtarları) kendi dizininde ayrı durur, kimse başkasınınkini görmez.
1. Yönetici olarak uygulamada *Ayarlar > Kullanıcılar > Davet oluştur*a bas (ya da `POST /api/admin/invites {"note": "Ali için"}`). Çıkan **davet kodunu** arkadaşına ilet. Kod tek kullanımlıktır, 7 gün geçerlidir; kullanılmamış kodu silebilirsin.
2. Arkadaşın APK'yı kurar (`https://<alan>/indir/techparkhunter.apk`), sunucu adresini girer, *Kayıt ol* ekranında davet kodu, e-posta, ad ve şifreyle hesabını açar.
3. Yeni hesap boş başlar: ana firma listesi ve ortak ilanlar gelir; Arama Profili, Hayat Belgesi, başvuran bilgileri ve yapay zeka sağlayıcısını kendisi doldurur/bağlar (her kullanıcı kendi ücretli hesabını kullanır).
4. Kullanıcıları *Ayarlar > Kullanıcılar*da görürsün, gerekirse silersin (verisiyle birlikte). Herkes kendi hesabını *Hesabı sil* ile silebilir; yönetici kendi hesabını silemez.

**Tek kullanıcılı eski kurulumdan geçiş (bir kez):** uygulamayı durdur, önce kuru çalıştır, sonra uygula:
```bash
cd deploy && docker compose stop api
docker compose run --rm api uv run --no-sync python -m scripts.migrate_to_multiuser --email SENIN@EPOSTA --name "Adın"
docker compose run --rm api uv run --no-sync python -m scripts.migrate_to_multiuser --email SENIN@EPOSTA --name "Adın" --apply
docker compose up -d
```
Betik önce `data/migration_backup/` altına yedek alır, eski şifreni 1 numaralı yönetici hesabına taşır (aynı şifreyle girersin), eski veritabanını `/app/data/users/1/tph.db`'ye kopyalar (`/db` volume'u salt okunur kaynak olarak olduğu gibi kalır) ve dosyaları `users/1/` altına taşır. Tekrar çalıştırmak bir şey değiştirmez. Taşınmamış eski kurulumla uygulama başlamaz ve günlüğe bu komutu yazar.

### 7. Arayüz (Netlify)
1. Netlify'da *Add new site > Import from Git*, bu repoyu seç.
2. **Base directory:** `mobile`, build command `npx expo export -p web --output-dir dist`, publish directory `mobile/dist`.
3. *Environment variables*: `VITE_API_BASE=https://benim.duckdns.org`.
4. Yayınlanan adresi `backend/.env` içindeki `ALLOWED_ORIGINS` değerine ekle ve `docker compose up -d` ile API'yi yeniden başlat.
5. Telefonda siteyi aç, "Ana ekrana ekle" ile uygulama olarak kur (iPhone'da Web Push için bu şarttır).

### 8. Gmail uygulama şifresi
Google hesabında 2 adımlı doğrulamayı aç, <https://myaccount.google.com/apppasswords> adresinden 16 haneli bir uygulama şifresi üret ve `GMAIL_APP_PASSWORD` olarak yaz (normal Google şifren değildir). Alternatif: Ayarlar ekranından sır kasasına da girebilirsin.

### 9. Yapay zeka sağlayıcıları
Varsayılan sağlayıcı yoktur; arayüzde *Sağlayıcılar* ekranından ekle. Anahtarlar şifreli kasada saklanır, geri gösterilmez.
- **Claude:** API anahtarı (<https://console.anthropic.com>) ya da aboneliğin için kendi bilgisayarında `claude setup-token` çalıştırıp çıkan token'ı yapıştır.
- **OpenAI:** <https://platform.openai.com/api-keys> adresinden API anahtarı.
- **Gemini:** <https://aistudio.google.com/apikey> adresinden ücretsiz AI Studio anahtarı.

### 10. LinkedIn oturumu
LinkedIn girişi sunucudaki tarayıcıda yapılır. *Faz 3'te canlı görünümle* anlatılacak (yer tutucu): telefondan canlı görünümü açıp oturumu elle açacaksın, uygulama şifreni hiçbir yerde saklamaz.

### 11. İsteğe bağlı: Tailscale ile LinkedIn trafiğini ev bağlantından geçirme
Sunucu IP'si veri merkezi IP'si olduğu için LinkedIn şüphelenebilir. Evdeki bir bilgisayarda Tailscale kur ve *exit node* olarak ilan et (`sudo tailscale up --advertise-exit-node`), sunucuda da `curl -fsSL https://tailscale.com/install.sh | sh && sudo tailscale up --exit-node=<ev-makinesi>` çalıştır. Ayrıntılar: <https://tailscale.com/kb/1103/exit-nodes>.

### 12. Yedekleme ve güncelleme
- **Yedek:** veriler `data` volume'unda durur (`shared.db` + kullanıcı başına `users/<id>/tph.db` ve dosyalar; `db` volume'u yalnızca taşınmadan önceki eski veritabanıdır). Uygulamadaki *Dışa aktar* (`/api/export`) ayarları, Arama Profilini, Hayat Belgesini, başvuruları ve ilanları sırsız zip yapar. Tam yedek için:
  ```bash
  docker run --rm -v deploy_db:/db -v deploy_data:/data -v $PWD:/out alpine tar czf /out/yedek-$(date +%F).tgz /db /data
  ```
  (Volume adlarını `docker volume ls` ile kontrol et.) `TPH_MASTER_KEY` değerini ayrıca sakla.
- **Güncelleme:** `git pull && cd deploy && docker compose up -d --build`.

### Otomatik yedek ve yedek çekme

Sunucu her gece 04:00'te her kullanıcı için `data/users/<id>/backups/auto/<tarih>/` altına SQLite yedeği ve
veri dizini arşivi (`data.tar.gz`, `browser_profile` ve `backups` hariç; `secret.key` ve `setup_code.txt` girmez),
04:10'da `data/backups/auto/` altına `shared.db` yedeği alır, son 7'yi tutar. `pull_backup.sh` bütün sunucunun
`data.tar.gz` arşivini (içinde `shared.db` ve `users/*/tph.db` çevrimiçi yedekleri) çeker. Kendi bilgisayarına çekmek için:
`TPH_SSH=ubuntu@IP TPH_SSH_KEY=~/.ssh/anahtar deploy/pull_backup.sh` (yedek `~/TechParkHunter-yedek/sunucu/<tarih>/`, son 14 kalır).
APK yayınlamak için `deploy/publish_apk.sh <apk> <sürüm> "<notlar>"`. Her zaman en yeni APK sabit adreste durur: `https://<alan>/indir/techparkhunter.apk` (sürümlü dosyaya sembolik bağ).

### 13. Claude bağlayıcısı (MCP)
TechPark Hunter, claude.ai'ye (telefondaki Claude uygulaması dahil) **özel bağlayıcı** olarak eklenebilen uzak bir MCP sunucusu sunar. Böylece Claude'a "bugünkü en uygun ilanlar neler, ilk 3'ü için paket hazırla" diyebilirsin.

**Önce HTTPS:** claude.ai yalnızca HTTPS adreslerine bağlanır. Bu repodaki Caddy ayarı (`deploy/Caddyfile`) zaten alan adını HTTPS ile API'ye yönlendirir, `/mcp` ve OAuth yolları (`/authorize`, `/token`, `/register`, `/.well-known/...`) aynı alan adından geçer, ek ayar gerekmez. `*.ts.net` ya da yalnızca yerel ağdan görünen adresler çalışmaz, adres internetten erişilebilir olmalı.

**Kurulum:**
1. `backend/.env` içine genel adresi yaz: `MCP_PUBLIC_URL=https://benim.duckdns.org` (sonunda `/` olmadan) ve API'yi yeniden başlat (`docker compose up -d`). Bu adres OAuth bulma bilgilerinde kullanılır, yanlışsa bağlantı kurulamaz.
2. Uygulamada **Menü > Claude bağlayıcısı** sayfasını aç, adresi kopyala (`https://benim.duckdns.org/mcp`).
3. claude.ai'de **Settings > Connectors > Add custom connector**: ad "TechPark Hunter", adres olarak kopyaladığın adres. OAuth istemci alanlarını boş bırak (otomatik kayıt kullanılır). Telefon uygulaması aynı hesaptaki bağlayıcıyı kullanır.
4. Açılan izin sayfasında **uygulama şifreni** gir ve "İzin ver"e bas. Şifre yanlış girilirse mevcut giriş hız sınırı geçerlidir (5 hatadan sonra birkaç dakika bekletir).

**Güvenlik sınırları (kodla garanti):**
- Erişim token'ı 1 saat, yenileme token'ı 30 gün geçerlidir ve her yenilemede değişir. Token'lar veritabanında yalnızca özet (hash) olarak durur.
- Bağlı istemcileri **Menü > Claude bağlayıcısı** sayfasından görür ve tek dokunuşla iptal edersin. İptal anında geçerli olur.
- Claude şunları yapabilir: ilan arama ve ayrıntı, ilan değerlendirme, başvuru paketi üretme ve görme, Arama Profilini okuma ve güncelleme (önceki sürüm yedeklenir), Hayat Belgesinde arama ve ekleme **önerisi** (onayına düşer), onay kuyruğunu okuma ve kuyruğa **taslak** ekleme, başvuru geçmişi ve istatistikler, şirket arama.
- Claude şunları **yapamaz** (bu yönde bir araç ya da kod yolu yoktur, testle doğrulanır): mail/davet/mesaj gönderme ya da onaylama, form doldurma ve başvurma, "başvuruldu" işaretleme, sırları ve sağlayıcı anahtarlarını okuma/yazma, Ayarlar'daki limitleri değiştirme.
- Yalnızca Claude'un geri dönüş adresleri (`https://claude.ai/api/mcp/auth_callback`, `https://claude.com/api/mcp/auth_callback`) ve yerel adresler (araç denemeleri için) kabul edilir.

**Sorun giderme:**
- *"Couldn't discover OAuth settings" / bağlanamadı:* `https://benim.duckdns.org/.well-known/oauth-protected-resource/mcp` adresini tarayıcıda aç. JSON dönmeli ve `resource` alanı `MCP_PUBLIC_URL` + `/mcp` olmalı. Dönmüyorsa `MCP_PUBLIC_URL` yanlış ya da Caddy'ye ulaşılamıyordur.
- *İzin sayfası "İstek süresi doldu" diyor:* izin sayfası 10 dakika geçerlidir, Claude'dan bağlantıyı yeniden başlat.
- *Şifre doğru ama 429:* hız sınırına takıldın, birkaç dakika bekle.
- *Bir süre sonra "yetkilendirme gerekli":* bağlantıyı Menü sayfasından iptal ettiysen ya da 30 gün kullanmadıysan Claude'da bağlayıcıyı yeniden yetkilendir.
- *Araç "henüz hazır değil" diyor:* ilgili modül (başvuru paketi ya da onay kuyruğu) sunucuda yüklü değil, güncelle.

### Lokal geliştirme
`cd backend && AUTH_REQUIRED=false uv run uvicorn app.main:app --reload` ve `cd mobile && npx expo start --web`.

Arayüz duman testi (gerçek backend, kopya veriyle; masaüstü+mobil ekran görüntüleri `~/.jcode/scratch/ui_real/shots/`): `cd backend && uv run python ../mobile/scripts/smoke_real.py`.

## 🛠️ CLI Komutları

| Komut | Açıklama |
|-------|----------|
| `make install` | Tüm bağımlılıkları kurar (backend + mobile + Playwright) |
| `make dev` | Backend + web arayüzünü birlikte başlatır |
| `make backend` | Sadece FastAPI backend'i başlatır |
| `make frontend` | Sadece Expo web arayüzünü başlatır |
| `make scrape SITE=<slug>` | Belirtilen tek bir siteyi scrape eder (örn. `make scrape SITE=itu_ari`) |
| `make scrape-all` | Tanımlı tüm siteleri sırayla scrape eder |
| `make clean` | `__pycache__`, SQLite DB ve scraped JSON dosyalarını temizler |

## 🧩 Yeni Site Ekleme

Yeni bir teknopark sitesi eklemek için **kod yazmanıza gerek yok** — sadece bir YAML dosyası:

1. `backend/app/scraping/sites/` altına `{slug}.yaml` dosyası oluşturun
2. Mevcut config'lerden birini (örn. `itu_ari.yaml`) şablon olarak kullanın:
   - `site`: isim, slug, base_url, company_list_url
   - `navigation`: `pagination` | `infinite_scroll` | `load_more` tipini ve ilgili selector'ları tanımlayın
   - `selectors`: şirket kartı ve alan selector'larını (`name`, `sector`, `description`, `website`, `logo`) tanımlayın; opsiyonel `detail_page` ile detay sayfası alanlarını ekleyin
   - `filters.sector_keywords`: sektör etiketleme için anahtar kelimeler
3. `GET /api/scrape/sites` endpoint'i otomatik olarak yeni siteyi listeler, `POST /api/scrape/{slug}` ile tarama başlatılabilir

Detaylı format için `architecture_plan.md` Bölüm 4'e bakın.

## 🧱 Teknoloji Yığını

| Katman | Teknoloji |
|--------|-----------|
| Backend | Python 3.12+, FastAPI, Pydantic |
| Scraping | Playwright (async), YAML config |
| Veri Depolama | JSON (kaynak veri) + SQLite (arama indeksi) |
| Frontend | Vite 6, React 19, React Router |
| UI | Vanilla CSS (tasarım sistemi), Lucide Icons |
| Başvuru İçeriği | Brief Template (LLM yok) + Claude Cowork (manuel, backend dışı) |
| Paket Yönetimi | uv (backend), npm (mobile) |

## 📁 Proje Yapısı

```
techparkhunter/
├── backend/
│   ├── app/
│   │   ├── main.py                 # FastAPI giriş noktası
│   │   ├── config.py                # Ayarlar
│   │   ├── api/routes/              # companies, scrape, ai endpoint'leri
│   │   ├── scraping/                # engine, parser, config_loader, sites/*.yaml
│   │   ├── ai/                      # profile.yaml, brief_template.py, service.py
│   │   ├── storage/                 # json_store, db, models
│   │   └── utils/
│   └── data/
│       ├── companies/               # Scrape edilmiş JSON dosyaları
│       └── applications/            # Üretilen brief'ler ({company_id}/brief.md)
├── mobile/
│   └── src/
│       ├── pages/                   # Dashboard, Companies, CompanyDetail, ScrapingPanel
│       ├── components/              # CompanyCard, FilterBar, AIGeneratorPanel, Toast, ...
│       └── services/api.js
├── architecture_plan.md
└── Makefile
```

## 📄 Lisans

MIT


## Tek arayüz

Web (masaüstü/iPhone) ve Android aynı Expo kod tabanından (`mobile/`) gelir. Geniş ekranda yan menü ve yan yana paneller açılır; tarayıcıdan "Uygulamayı yükle" ile masaüstü uygulaması olarak kurulabilir. `deploy/sync.sh` web derlemesini sunucuya gönderir.
