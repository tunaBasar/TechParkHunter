# TechPark Hunter

İş başvurusu hattı. Bilgisayarda masaüstü uygulaması olarak açılır, Claude Desktop'a bağlanır, formları Chrome/Edge eklentisi doldurur. Hepsi aynı sunucuya bağlanır.

Bir yapay zeka asistanıyla kuruyorsan asistana önce [AGENTS.md](AGENTS.md) dosyasını okut.

## 1. Ne işe yarar

Dört adımlık hat:

1. **İlan al**: sunucu kaynaklardan ve e-posta iş alarmlarından ilan toplar, Arama Profiline göre süzer.
2. **ATS puanı**: her ilan için CV'nin ATS uyumunu kodla hesaplar. Yapay zeka harcamaz.
3. **Puanı arttır**: Hayat Belgende olup CV'nde olmayan, ilanın istediği becerileri bulur ve ilana özel CV yazar. Sonucu sayıyla gösterir: `ATS 54 -> 71 · eklenen: Docker · eksik: AWS`. Eksik beceri uydurulmaz, Hayat Belgende yoksa eklenmez.
4. **Başvur**: başvuru sayfasını açar, eklenti formu doldurur. Gönder düğmesine sen basarsın, sonra uygulamada **Başvurdum**'a basarsın.

Yanında **teknokent e-postası**: profiline uyan teknokent firmalarına kısa e-posta taslakları hazırlar. Taslaklar **Onay bekleyenler**'e düşer, sen onaylamadan gitmez.

Durum uygulamada tutulur. Claude Desktop sohbeti ilanı, puanı ve paketi araçlarla okur, bağlam taşımak zorunda kalmaz. Kodla yapılabilen her iş kodla yapılır, yapay zeka yalnız yazı için kullanılır.

Her kullanıcı kendi yapay zeka hesabını bağlar. Kullanıcıların verisi birbirinden ayrıdır.

## 2. Kurulum

Hazır sunucu davetle çalışır. Davet kodunu sunucuyu işleten kişiden iste. Kod tek kullanımlıktır ve 7 gün geçerlidir. Aşağıda `<alan>` sunucunun adresidir.

1. **Uygulamayı aç**: Chrome ya da Edge'de `https://<alan>` adresini aç. **Kayıt ol** ekranında davet kodu, e-posta, ad ve en az 8 karakterlik şifreyle hesap aç.
2. **Uygulamayı yükle**: adres çubuğunun sağındaki yükle simgesine bas. Menüden de olur: **Kaydet ve paylaş > Uygulamayı yükle**. Uygulama kendi penceresinde açılır.
3. **Eklentiyi kur**: `https://<alan>/indir/eklenti.html` sayfasından zip'i indir, adımlar sayfada ve [extension/README.md](extension/README.md) dosyasında. Yan panelde sunucu adresi, e-posta ve şifreyle giriş yap.
4. **Claude Desktop'a bağla**: Claude Desktop'ta **Settings > Connectors > Add custom connector**, adres `https://<alan>/mcp`, OAuth alanları boş. Açılan izin sayfasında uygulama şifrenle gir, **İzin ver**. Uygulamadaki **Claude Desktop'a bağla** ekranı adresi kopyalar ve bağlantı durumunu gösterir.
5. **Sağlayıcılar**: uygulamanın kendi yazı işleri için bir yapay zeka hesabı bağla.
   - Claude: **CLI / abonelik** seçip kendi bilgisayarında `claude setup-token` çıktısını yapıştır ya da console.anthropic.com API anahtarı gir.
   - OpenAI: platform.openai.com API anahtarı. Gemini: aistudio.google.com API anahtarı.
   - Anahtar sunucuda şifreli saklanır, bir daha gösterilmez. **Bağlantıyı dene** ile kontrol et.
6. **Hayat Belgesi**: kendini anlatan metni ve belgelerini `.md`, `.txt` ya da `.pdf` olarak yükle. CV ve ön yazı yalnız buradaki gerçekleri kullanır.
7. **Başvuran bilgileri**: ad, e-posta, şehir gibi form alanları ve CV başlığı buradan gelir.
8. **CV.pdf**: bugünkü CV'ni PDF olarak yükle. ATS temel puanı bu dosyadan hesaplanır, "puanı arttır" adımı bu temelin üstüne ekler. Yüklemezsen temel puan Hayat Belgesinin tamamından hesaplanır ve gerçek CV'ni temsil etmez.
9. **Arama Profili ve Arama planı**: ne aradığını düz metinle yaz: rol, şehir, uzaktan çalışma, deneyim, istemediğin şirketler. Aynı ekranda **Hazırla** arama planını üretir, istersen **Elle yaz**.
10. **Kaynaklar**: ilan kaynaklarını aç ya da kapat, e-posta iş alarmlarını kur. Kapalı kaynağın ilanları listelerde görünmez, kaynak açılınca geri gelir.

Kurulum ekranı bu adımları sırayla gösterir, kenar çubuğundaki **Kurulum** ile yeniden açılır. Kurulum, **Bugün** ekranında **Ara**'ya basıp ilerlemeyi görünce biter.

## 3. Claude Desktop ile örnek akış

| Sen | Claude |
|---|---|
| "Bugünkü en uygun 5 ilan" | Başlık, şirket ve `ATS 54 -> 71 mümkün` satırıyla listeler. |
| "Bu ilanın ATS'sini arttır" | Eklenebilir ve eksik becerileri söyler, CV'yi yazar ve kaydeder: `ATS 54 -> 71, eklenen: Docker`. Uygulama metni Hayat Belgesine göre kodla denetler, desteksiz cümleyi düşürür, PDF üretir. |
| "Başvuruya hazırla" | Başvuru adresini ve CV PDF bağlantısını verir. Sen sayfayı açarsın, eklenti doldurur, Gönder'e basarsın, uygulamada **Başvurdum**'a basarsın. |
| "İzmir teknokentlerine e-posta taslağı" | Uygun firmaları bulur, her birine kısa taslak yazar ve **Onay bekleyenler**'e koyar. |

Claude başvuru gönderemez, başvuruyu işaretleyemez, e-posta onaylayamaz ve sırları okuyamaz. Araçların listesi [docs/gelistirme.md](docs/gelistirme.md) dosyasında.

## 4. Günlük kullanım

- **Ara**: Bugün ekranındaki düğme. Toplama ve puanlama sen basınca başlar, ilerleme tek satırda görünür. **Durdur** ile kesersin.
- **İlan kartları**: puana göre sıralı. Kartta ATS puanı ve uygunsa ulaşılabilecek puan yazar. İlan detayında önce ve sonra puanı, eklenen ve eksik beceriler görünür.
- **Başvur**: ilan detayında. CV ve ön yazı hazırlanır, başvuru sayfası açılır, eklenti formu doldurur.
- **Başvurularım**: aşamalar başvuruldu, yanıt, mülakat, teklif, ret ve geri çekildi. Aşamayı elle değiştirirsin.
- **Teknokent kampanyası**: teknokent firma listeleri ve e-posta taslakları. Gönderim **Onay bekleyenler**'den senin onayınla olur.

### Güvenlik kuralları

Bunlar kodla ve testle korunur:

- Gönder ve başvur düğmesine her zaman sen basarsın. Eklenti, uygulama ve Claude hiçbir formu, e-postayı ya da mesajı kendiliğinden göndermez.
- Şifre ve TC numarası alanları doldurulmaz, kaydedilmez.
- Pazarlama ve bülten kutuları işaretlenmez. KVKK ve onay kutuları sana bırakılır.
- Aynı ilana ya da aynı firmaya daha önce başvurduysan uyarı çıkar.
- API anahtarları ve şifreler yapay zekaya gönderilmez, günlüğe yazılmaz.

## 5. Kendi sunucunu kurmak

### Gereksinimler

- 80 ve 443 portları açık bir Linux sunucu. ARM64 ve x86 çalışır.
- Docker ve Docker Compose.
- Bir alan adı. Alan adın yoksa sunucu IP'sini tireli yazıp sslip.io kullan: `203.0.113.10` için `203-0-113-10.sslip.io`. Caddy sertifikayı kendisi alır.
- Yerel makinede git, ssh, rsync, Node.js ve npm. `deploy/sync.sh` web uygulamasını ve eklentiyi yerelde derler.

### Ayarlar

Sunucuda depo `~/techparkhunter` dizininde durur. İlk kez:

```bash
git clone <depo-adresi> ~/techparkhunter
cd ~/techparkhunter
cp backend/.env.example backend/.env
echo "DOMAIN=<alan>" > deploy/.env
python3 -c "import base64,os;print(base64.urlsafe_b64encode(os.urandom(32)).decode())"
```

`backend/.env` içinde:

| Anahtar | Değer |
|---|---|
| `TPH_MASTER_KEY` | Yukarıdaki komutun çıktısı. Sır kasasının anahtarı. Sunucu dışında yedekle, kaybedersen kayıtlı API anahtarları çözülemez. |
| `AUTH_REQUIRED` | `true` |
| `ALLOWED_ORIGINS` | `https://<alan>`. Virgülle birden fazla adres yazılabilir. |
| `MCP_PUBLIC_URL` | `https://<alan>`, sonda `/` yok. Claude Desktop bağlantısı bunu kullanır. |
| `TPH_SETUP_CODE` | İsteğe bağlı. Boşsa kurulum kodu otomatik üretilir. |
| `GMAIL_ADDRESS`, `GMAIL_APP_PASSWORD` | İsteğe bağlı. Kullanıcılar bunu uygulamadan da girebilir. |

`DATA_DIR` ve `DATABASE_URL` satırlarını sil ya da yoruma al. Boş kalırlarsa compose Dockerfile'daki değerleri boşla ezer.

### Yayına alma

Yerel makineden, değişiklikler commit edildikten sonra:

```bash
TPH_SSH=<kullanici>@<alan> TPH_SSH_KEY=~/.ssh/anahtar deploy/sync.sh
```

Betik commit edilmiş HEAD'i, derlenmiş web uygulamasını ve eklentiyi gönderir, sunucuda `docker compose up -d --build` çalıştırır ve `https://<alan>/health` adresinin `{"status":"healthy"}` döndüğünü kontrol eder. `.env` dosyaları ve veriler gönderilmez.

### İlk kullanıcı ve davetler

1. `https://<alan>` adresini aç. İlk hesap yönetici olur ve kurulum kodu ister.
2. Kurulum kodunu sunucuda oku:
   ```bash
   cd ~/techparkhunter/deploy && docker compose exec api cat /app/data/setup_code.txt
   ```
   Kod API günlüğünde de `KURULUM KODU` satırında görünür. Kurulum bitince dosya silinir.
3. Davet: kenar çubuğunda **Arkadaşlar** ekranından oluştur. API karşılığı `POST /api/admin/invites`.

### Yedekleme

- Sunucu her gece kullanıcı başına otomatik yedek alır, son 7'yi tutar.
- Yerel makineye çekmek için:
  ```bash
  TPH_SSH=<kullanici>@<alan> TPH_SSH_KEY=~/.ssh/anahtar deploy/pull_backup.sh
  ```
  Yedek `~/TechParkHunter-yedek/sunucu/<tarih>/` altına gelir, son 14 kalır. Sırlar yedeğe girmez.
- `TPH_MASTER_KEY` değerini ayrıca sakla.

## 6. Yapay zeka asistanına kurdurmak

Asistana yapıştırabileceğin istemler:

```text
Bu repoyu oku ve AGENTS.md'ye uy. Hazır sunucuda masaüstü uygulamasını, eklentiyi ve Claude Desktop bağlantısını kurmama yardım et.
```

```text
Bu repoyu oku ve AGENTS.md'ye uy. TechPark Hunter'ı kendi Linux sunucuma kur ve ilk yönetici hesabını açmama yardım et.
```

Asistan senden şunları ister:

- Hazır sunucu için: sunucu adresi, davet kodu, kullanacağın e-posta.
- Kendi sunucun için: sunucu IP'si ya da alan adı, SSH kullanıcısı ve anahtar dosyasının yolu.
- Yapay zeka anahtarını asistana verme. Anahtarı uygulamada kendin gir.

Asistan şunları yapmaz: senin yerine başvuru göndermez, şifre ya da API anahtarını dosyaya ve sohbete yazmaz, sorulmadan hesap ayarı değiştirmez, `TPH_MASTER_KEY` değerini yedeklemeden yeniden üretmez.

## 7. Geliştirme

| Dizin | İçerik |
|---|---|
| `backend/` | FastAPI sunucusu, Python 3.12, uv |
| `web/` | Expo web uygulaması, masaüstü |
| `engine/` | Form doldurma motoru, TypeScript |
| `extension/` | Chrome/Edge eklentisi, WXT |
| `deploy/` | Docker, Caddy ve yayın betikleri |
| `docs/` | API sözleşmesi, tasarım ve geliştirme notları |

Yerelde çalıştırma, `make dev` ikisini birlikte başlatır:

```bash
cd backend && uv sync && AUTH_REQUIRED=false uv run uvicorn app.main:app --reload --port 8000
cd web && npm install && npx expo start --web
```

Testler:

```bash
cd backend && uv run pytest -q
cd web && npx tsc --noEmit && npx jest
cd engine && npm test
cd extension && npm test && npm run typecheck
```

Ayrıntılar: [docs/api_contract.md](docs/api_contract.md), [docs/gelistirme.md](docs/gelistirme.md), [docs/design/2026-12-arayuz.md](docs/design/2026-12-arayuz.md), [engine/README.md](engine/README.md).

## 8. Sorun giderme

- **"Sunucuya bağlanılıyor" yazısında kalıyor**: tarayıcıda `https://<alan>/health` adresini aç. Açılmıyorsa sunucu kapalıdır.
- **"Uygulamayı yükle" görünmüyor**: Chrome ya da Edge kullan ve adresin `https://` ile başladığını kontrol et.
- **Claude Desktop bağlanamıyor**: `https://<alan>/.well-known/oauth-protected-resource/mcp` adresini aç. JSON dönmeli ve `resource` alanı `https://<alan>/mcp` olmalı. Değilse sunucudaki `MCP_PUBLIC_URL` yanlıştır.
- **Eklenti formu doldurmuyor**: eklenti yan panelinde giriş yaptığını ve sunucu adresinin doğru olduğunu kontrol et, sonra sayfayı yenile.
- **ATS puanı artmıyor**: CV.pdf yüklü mü bak. Eksik beceri Hayat Belgende yoksa eklenmez, biliyorsan Hayat Belgene sen ekle.
- **Claude kullanım sınırı doldu**: abonelik sınırı açılana kadar uygulamanın yapay zeka işleri durur, mesajda açılış saati yazar. Bekle ya da Sağlayıcılar'dan başka bir sağlayıcı ekle.
- **Indeed sunucudan sonuç vermiyor**: Indeed veri merkezi IP'lerini engeller. Indeed iş alarmını e-postayla kur, Kaynaklar ekranı adımları gösterir.
