# TechPark Hunter

İş arama ve başvuru asistanı. Android uygulaması, web arayüzü ve Chrome/Edge eklentisi aynı sunucuya bağlanır.

Bir yapay zeka asistanıyla kuruyorsan asistana önce [AGENTS.md](AGENTS.md) dosyasını okut.

## 1. Ne işe yarar

İlanları toplar, senin profiline göre değerlendirir ve başvuruyu hazırlar. Akış şöyle:

1. **Ara**: önce kayıtlı ilanlara bakar, sonra internette arar, en son Android uygulaması LinkedIn ve Indeed'de arar.
2. Yapay zeka her ilanı Arama Profiline göre değerlendirir ve uygun olanları öne çıkarır.
3. **Başvur** dediğin ilan için ilana özel CV ve ön yazı hazırlanır.
4. Uygulama içi tarayıcı başvuru formunu doldurur, eksik alanları gösterir.
5. **Gönder**'e sen basarsın. İstersen Ayarlar'dan eksiksiz formları toplu başvuruda kendisi göndersin diye açabilirsin.

Her kullanıcı kendi yapay zeka hesabını bağlar. Kullanıcıların verisi birbirinden ayrıdır.

## 2. Hazır sunucuyu kullanmak

Hazır sunucu davetle çalışır. Davet kodunu Tuna'dan iste. Kod tek kullanımlıktır ve 7 gün geçerlidir.

### Android

1. Android cihazın tarayıcısında `https://<sunucu>/indir/techparkhunter.apk` adresini aç ve APK'yı indir. Hazır sunucunun adresi uygulamanın giriş ekranında varsayılan olarak gelir.
2. APK'yı aç. Android bilinmeyen kaynaktan kurulum izni ister, tarayıcına bu izni ver.
3. Uygulamayı aç, **Kayıt ol** ekranında davet kodu, e-posta, ad ve şifreyle hesabını aç. Şifre en az 8 karakter.
4. Kurulum sihirbazı açılır. Adımlar aşağıdaki 3. bölümde.

Yeni sürüm çıkınca **Ben** ekranında güncelleme kartı görünür. Kart APK'yı indirir.

### Bildirim yakalamalı sürüm

Bu sürüm LinkedIn, Indeed, Kariyer.net gibi iş uygulamalarının bildirimlerini okuyup ilan ipucu olarak kaydeder. Diğer uygulamaların bildirimleri okunmaz. Varsayılan APK'da bu özellik yoktur.

- Hesabında bu sürüm açıldıysa güncelleme kartı seni bildirimli APK'ya yönlendirir. Ayrı bir şey indirmen gerekmez. Açılmasını Tuna'dan iste.
- Play Protect kurulumu engelleyebilir. Play Store'da **Play Protect > Ayarlar** bölümünden taramayı kapat, kurulum bitince geri aç.
- Kurduktan sonra **Ayarlar > Bildirimler** bölümünde **İzin ver**'e bas. Android'in Bildirim erişimi ekranı açılır, TechPark Hunter'ı aç.
- Anahtar gri ve açılmıyorsa: **Uygulama bilgisini aç**, sağ üstteki üç nokta, **Kısıtlı ayarlara izin ver**, geri dön ve **İzin ver**'e yeniden dokun.

### Masaüstü

- **Web arayüzü**: tarayıcıda `https://<sunucu>` adresini aç, aynı hesapla giriş yap. Uygulama içi form doldurma yalnız Android'de ve eklentide çalışır.
- **Chrome/Edge eklentisi**: `https://<sunucu>/indir/eklenti.html` sayfasından zip dosyasını indir. Kurulum adımları [extension/README.md](extension/README.md) dosyasında. Yan panelde sunucu adresi, e-posta ve şifreyle giriş yapılır.

## 3. İlk kurulum, uygulama içinde

Sihirbazı sonradan **Ben > Kurulum sihirbazı** ile yeniden açabilirsin.

1. **Yapay zeka bağla**: **Ben > Sağlayıcılar**.
   - Claude: **CLI / abonelik** seçip kendi bilgisayarında `claude setup-token` çıktısını yapıştır ya da console.anthropic.com API anahtarı gir.
   - OpenAI: platform.openai.com API anahtarı.
   - Gemini: aistudio.google.com API anahtarı.
   - Anahtar sunucuda şifreli saklanır, bir daha gösterilmez. **Bağlantıyı dene** ile kontrol et.
   - **Tüm önerileri uygula** her görevi önerilen sağlayıcı ve modele atar.
   - Abonelik kullanım sınırına gelirse arama durur ve ekranda sınırın ne zaman açılacağı yazar. Sınır açılınca Ara'ya yeniden bas.
2. **Hayat Belgesi**: **Ben > Hayat Belgesi**. CV'ni ve kendini anlatan bir metin yükle. Yapay zeka CV ve ön yazıda yalnız buradaki gerçekleri kullanır. Zenginleştirme önerileri onayına düşer.
3. **Başvuran bilgileri**: **Ben > Başvuran bilgileri**. Ad, e-posta, şehir gibi form alanları ve CV başlığı buradan gelir.
4. **Arama Profili**: **Ben > Arama Profili**. Ne aradığını düz metinle yaz: rol, şehir, uzaktan çalışma, deneyim, istemediğin şirketler. Her değerlendirme bunu kullanır.
5. **Arama planı**: aynı ekranda **Hazırla**. Android uygulaması LinkedIn ve Indeed'de bu plana göre arar. İstersen **Elle yaz**.
6. **Platformlar**: **Ben > Platformlar**. LinkedIn ve Indeed araması Android uygulamasından yapılır, LinkedIn için giriş gerekmez. Kariyer.net, Youthall gibi siteler buradan bağlanır.
7. **İsteğe bağlı**:
   - **Ayarlar > Gmail**: Gmail adresi ve Google uygulama şifresi girersen iş alarmı e-postaları okunur. Önerilen alarmlar **Ben > Platformlar** ekranında.
   - **Ayarlar > Otomatik arama**: varsayılan kapalı. Açarsan sunucu seçtiğin saatlerde aramayı başlatır, LinkedIn ve Indeed aşaması uygulama açılınca tamamlanır. Günde en çok 3 saat.

## 4. Günlük kullanım

- **Ara**: akış ekranındaki düğme. Arama sen basınca başlar. Sunucu kaynakları ile Android uygulamasının LinkedIn ve Indeed araması aynı anda yürür, ilerleme tek satırda görünür. Aynı gün ikinci arama yalnız son 24 saate bakar.
- **Durdur**: arama sürerken. O ana kadar ilan toplandıysa **Puanla** ile yalnız onları puanlatabilirsin.
- **Toplu başvuru**: Bugün'de "N ilana başvurmanı öneriyor" kartı. İstemediklerinin işaretini kaldır, **N ilana başvur**'a bas. CV'ler hazırlanır, ilanlar sırayla açılıp doldurulur. Senden bir şey bekleyen formda sayfa açık kalır, üstte eksikler yazar; Gönder'e basınca sıradakine geçer.
- **İlan kartları**: uygun ilanlar puana göre sıralanır, neden uygun olduğu tek satırda yazar.
- **Başvur**: ilan sayfasında. CV ve ön yazı bu noktada hazırlanır, sonra uygulama içi tarayıcı başvuru sayfasını açar ve formu doldurur. Alttaki panel dolan ve eksik alanları, kopyalanabilir cevapları ve ön yazıyı gösterir.
- **Başvurularım**: aşamalar başvuruldu, yanıt, mülakat, teklif, ret ve geri çekildi. Aşamayı elle değiştirebilirsin.
- **Paylaş**: başka bir uygulamadaki ilan bağlantısını TechPark Hunter'a paylaşınca ilan kaydedilir.

### Güvenlik kuralları

Bunlar kodla ve testle korunur:

- Doldurma motoru Gönder düğmesine kendiliğinden basmaz. İki istisna, ikisi de varsayılan kapalı ve senin onayınla:
  - LinkedIn Easy Apply: her başvuru için ekrandaki onay kartına senin basman gerekir, günlük sınırı vardır.
  - Toplu başvuru, Ayarlar > **Form tamamsa kendisi göndersin** açıksa: yalnız senin onayladığın listedeki ilanlarda, onaydan sonraki 24 saat içinde ve form eksiksizse gönderir. Captcha, giriş, KVKK ya da şartlar onayı, cevaplanmamış zorunlu soru, eksik CV ya da şifre/TC isteyen alan varsa göndermez, sayfayı sana açar.
- Şifre ve TC numarası alanları doldurulmaz, kaydedilmez.
- Pazarlama ve bülten kutuları işaretlenmez. KVKK ve onay kutuları sana bırakılır.
- Aynı ilana ya da aynı firmaya daha önce başvurduysan uyarı çıkar.
- API anahtarları ve şifreler yapay zekaya gönderilmez, günlüğe yazılmaz.

## 5. Kendi sunucunu kurmak

### Gereksinimler

- 80 ve 443 portları açık bir Linux sunucu. ARM64 ve x86 çalışır.
- Docker ve Docker Compose.
- Bir alan adı. Alan adın yoksa sunucu IP'sini tireli yazıp sslip.io kullan: `203.0.113.10` için `203-0-113-10.sslip.io`. Caddy sertifikayı kendisi alır.
- Yerel makinede git, ssh, rsync, Node.js ve npm. `deploy/sync.sh` web arayüzünü yerelde derler.

### Ayarlar

Sunucuda depo `~/techparkhunter` dizininde durur. İlk kez:

```bash
git clone https://github.com/tunaBasar/TechParkHunter.git ~/techparkhunter
cd ~/techparkhunter
cp backend/.env.example backend/.env
echo "DOMAIN=203-0-113-10.sslip.io" > deploy/.env
python3 -c "import base64,os;print(base64.urlsafe_b64encode(os.urandom(32)).decode())"
```

`backend/.env` içinde:

| Anahtar | Değer |
|---|---|
| `TPH_MASTER_KEY` | Yukarıdaki komutun çıktısı. Sır kasasının anahtarı. Sunucu dışında yedekle, kaybedersen kayıtlı API anahtarları çözülemez. |
| `AUTH_REQUIRED` | `true` |
| `ALLOWED_ORIGINS` | `https://<alan>`. Virgülle birden fazla adres yazılabilir. |
| `MCP_PUBLIC_URL` | `https://<alan>`, sonda `/` yok. Claude bağlayıcısı için. |
| `TPH_SETUP_CODE` | İsteğe bağlı. Boşsa kurulum kodu otomatik üretilir. |
| `GMAIL_ADDRESS`, `GMAIL_APP_PASSWORD` | İsteğe bağlı. Kullanıcılar bunu uygulamadan da girebilir. |

`DATA_DIR` ve `DATABASE_URL` satırlarını silin ya da yoruma alın. Boş bırakılırsa compose Dockerfile'daki değerleri boşla ezer.

### Yayına alma

Yerel makineden, değişiklikler commit edildikten sonra:

```bash
TPH_SSH=ubuntu@203.0.113.10 TPH_SSH_KEY=~/.ssh/anahtar deploy/sync.sh
```

Betik commit edilmiş HEAD'i ve derlenmiş web arayüzünü gönderir, sunucuda `docker compose up -d --build` çalıştırır ve `https://<alan>/health` adresinin `{"status":"healthy"}` döndüğünü kontrol eder. `.env` dosyaları ve veriler gönderilmez.

### İlk kullanıcı ve davetler

1. Uygulamayı ya da `https://<alan>` adresini aç. İlk hesap yönetici olur ve kurulum kodu ister.
2. Kurulum kodunu sunucuda oku:
   ```bash
   cd ~/techparkhunter/deploy && docker compose exec api cat /app/data/setup_code.txt
   ```
   Kod API günlüğünde de `KURULUM KODU` satırında görünür. Kurulum bitince dosya silinir.
3. Davet: **Ben > Arkadaşlar** ekranında davet oluştur. API karşılığı `POST /api/admin/invites`.

### Yedekleme

- Sunucu her gece kullanıcı başına otomatik yedek alır, son 7'yi tutar.
- Yerel makineye çekmek için:
  ```bash
  TPH_SSH=ubuntu@203.0.113.10 TPH_SSH_KEY=~/.ssh/anahtar deploy/pull_backup.sh
  ```
  Yedek `~/TechParkHunter-yedek/sunucu/<tarih>/` altına gelir, son 14 kalır. Sırlar yedeğe girmez.
- `TPH_MASTER_KEY` değerini ayrıca sakla.

### Kendi sunucu adresinle APK

Uygulama giriş ekranında **Sunucu adresini değiştir** ile başka sunucuya bağlanabilir, yani hazır APK kendi sunucunla da çalışır. Varsayılan adresi değiştirmek istersen `mobile/src/lib/storage.ts` içindeki `MOBILE_DEFAULT_SERVER` değerini değiştir ve derle.

Derleme için Android SDK ve JDK gerekir:

```bash
cd mobile
npm ci
npx expo prebuild -p android --clean
cd android
./gradlew assembleRelease -PreactNativeArchitectures=arm64-v8a -Pexpo.useLegacyPackaging=true
```

- Çıktı: `mobile/android/app/build/outputs/apk/release/app-release.apk`.
- `-PreactNativeArchitectures=arm64-v8a` yalnız 64 bit ARM cihazlar için derler, APK küçülür.
- Yayın imzası için prebuild'den önce şu dört değişkenin hepsini ver: `TPH_KEYSTORE_PATH`, `TPH_KEYSTORE_PASSWORD`, `TPH_KEY_ALIAS`, `TPH_KEY_PASSWORD`. Biri eksikse debug imzası kullanılır. Güncellemelerin üstüne kurulabilmesi için her sürümü aynı anahtarla imzala.
- Bildirim yakalamalı sürüm: prebuild'i `TPH_NOTIFY_LISTENER=1 npx expo prebuild -p android --clean` ile çalıştır.
- Sürüm numarası `mobile/app.config.ts` içinde: `version` ve `versionCode`. Her yayında ikisini de artır.

Yayınlama:

```bash
TPH_SSH=ubuntu@203.0.113.10 TPH_SSH_KEY=~/.ssh/anahtar deploy/publish_apk.sh app-release.apk 1.4.3 "Sürüm notu" [bildirimli.apk]
TPH_SSH=ubuntu@203.0.113.10 TPH_SSH_KEY=~/.ssh/anahtar deploy/publish_apk.sh --notify-only bildirimli.apk 1.4.3 "Sürüm notu"
```

En yeni APK sabit adreste durur: `/indir/techparkhunter.apk`, bildirimli olan `/indir/bildirimli.apk`. Uygulamadaki güncelleme kartı `latest.json` dosyasını okur. Bir kullanıcıya bildirimli sürümü sunmak için o kullanıcının `app_variant` ayarı `notify` olmalı.

## 6. Yapay zeka asistanına kurdurmak

Asistana yapıştırabileceğin istemler:

```text
Bu repoyu oku ve AGENTS.md'ye uy. Hazır sunucuya bağlanan Android uygulamasını kurmama ve ilk ayarları yapmama yardım et.
```

```text
Bu repoyu oku ve AGENTS.md'ye uy. TechPark Hunter'ı kendi Linux sunucuma kur, ilk yönetici hesabını açmama ve APK'yı kendi adresimle yayınlamama yardım et.
```

Asistan senden şunları ister:

- Hazır sunucu için: davet kodu, kullanacağın e-posta.
- Kendi sunucun için: sunucu IP'si ya da alan adı, SSH kullanıcısı ve anahtar dosyasının yolu, APK imzalayacaksan keystore bilgileri.
- Yapay zeka anahtarını asistana verme. Anahtarı uygulamada kendin gir.

Asistan şunları yapmaz: senin yerine başvuru göndermez, şifre ya da API anahtarını dosyaya ve sohbete yazmaz, sorulmadan hesap ayarı değiştirmez, `TPH_MASTER_KEY` değerini yedeklemeden yeniden üretmez.

## 7. Geliştirme

| Dizin | İçerik |
|---|---|
| `backend/` | FastAPI sunucusu, Python 3.12, uv |
| `mobile/` | Expo uygulaması: Android ve web arayüzü |
| `engine/` | Form doldurma motoru, TypeScript |
| `extension/` | Chrome/Edge eklentisi, WXT |
| `deploy/` | Docker, Caddy ve yayın betikleri |
| `docs/` | API sözleşmesi, tasarım ve geliştirme notları |

Yerelde çalıştırma:

```bash
cd backend && uv sync && AUTH_REQUIRED=false uv run uvicorn app.main:app --reload --port 8000
cd mobile && npm install && npx expo start --web
```

Testler:

```bash
cd backend && uv run pytest -q
cd mobile && npx tsc --noEmit && npx jest
cd engine && npm test
cd extension && npm test && npm run typecheck
```

Arayüz duman testi, gerçek backend ile: `cd backend && uv run python ../mobile/scripts/smoke_real.py`.

Ayrıntılar: [docs/api_contract.md](docs/api_contract.md), [docs/gelistirme.md](docs/gelistirme.md), [docs/design/2026-12-arayuz.md](docs/design/2026-12-arayuz.md), [engine/README.md](engine/README.md).

## 8. Sorun giderme

- **Play Protect kurulumu engelliyor**: Play Store'da Play Protect taramasını kurulum süresince kapat, sonra geri aç. Bu çoğunlukla bildirimli sürümde olur.
- **"Sunucuya bağlanılıyor" yazısında kalıyor**: tarayıcıda `https://<sunucu>/health` adresini aç. Açılmıyorsa sunucu kapalıdır. Açılıyorsa giriş ekranında **Sunucu adresini değiştir** ile adresin doğru olduğunu kontrol et.
- **LinkedIn 429 ya da sınır**: LinkedIn çok sık istek görünce geçici olarak sınırlar. Uygulama aynı adresi birkaç kez dener, art arda sınır gelirse LinkedIn'i 2 saat bırakır. Doğrulama ya da giriş sayfası çıkarsa o gün bir daha denemez.
- **Claude kullanım sınırı doldu**: abonelik sınırı açılana kadar arama yapılamaz, mesajda açılış saati yazar. Ya bekle ya da Sağlayıcılar'dan başka bir sağlayıcı ekleyip görevlere ata.
- **Indeed sunucudan sonuç vermiyor**: Indeed veri merkezi IP'lerini engeller. Indeed araması Android uygulamasından yapılır. Uygulamada Indeed'e giriş yapmış ol ve Ara'yı uygulamadan başlat.
- **Bildirim izni açılmıyor**: 2. bölümdeki kısıtlı ayar adımlarını uygula. Seçenek yoksa uygulamayı Play Protect kapalıyken yeniden kur.
