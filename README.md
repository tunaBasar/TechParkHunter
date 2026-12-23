# TechPark Hunter

İş başvurusu hattı. Yalnız masaüstü uygulamasıdır, Linux ve Windows için. Kendi bilgisayarında çalışır ve Claude Desktop'a bağlanır. Mobil uygulama, tarayıcı eklentisi, uzak sunucu, hesap ve giriş yoktur. Arayüz Edge, Chrome ya da Chromium'un uygulama penceresinde açılır.

Bir yapay zeka asistanıyla kuruyorsan asistana önce [AGENTS.md](AGENTS.md) dosyasını okut.

## 1. Ne işe yarar

Dört adımlık hat:

1. **İlan al**: yerel arka uç kaynaklardan ve e-posta iş alarmlarından ilan toplar, Arama Profiline göre süzer.
2. **ATS puanı**: her ilan için CV'nin ATS uyumunu kodla hesaplar. Yapay zeka harcamaz.
3. **Puanı arttır**: Hayat Belgende olup CV'nde olmayan, ilanın istediği becerileri bulur ve ilana özel CV yazar. Sonucu sayıyla gösterir: `ATS 54 -> 71 · eklenen: Docker · eksik: AWS`. Eksik beceri uydurulmaz, Hayat Belgende yoksa eklenmez.
4. **Başvur**: başvuru sayfasını açar, CV PDF'ini ve ön yazıyı hazır verir. Formu sen doldurur, Gönder düğmesine sen basarsın, sonra uygulamada **Başvurdum**'a basarsın.

Yanında **teknokent e-postası**: profiline uyan teknokent firmalarına kısa e-posta taslakları hazırlar. Taslaklar **Onay bekleyenler**'e düşer, sen onaylamadan gitmez.

Durum uygulamada tutulur. Claude Desktop sohbeti ilanı, puanı ve paketi araçlarla okur, bağlam taşımak zorunda kalmaz. Kodla yapılabilen her iş kodla yapılır, yapay zeka yalnız yazı için kullanılır.

Kendi yapay zeka hesabını bağlarsın. Verilerin bilgisayarındaki uygulama veri dizininde tutulur.

## 2. Kurulum

Gereksinim: Windows 10/11 (Edge yerleşiktir) ya da Linux masaüstü ile Chrome, Edge veya Chromium. İnternet kurulumda bağımlılıkları indirmek için, kullanımda ilan kaynakları ve yapay zeka sağlayıcın için gerekir. Node.js gerekmez, web arayüzü pakette derlenmiş gelir.

Paketler [GitHub Releases](https://github.com/tunaBasar/TechParkHunter/releases) sayfasındadır. Depo özeldir, erişimi olanlar indirir. Sürümle birlikte `TechParkHunter-1.0.1-SHA256SUMS.txt` dosyasını da indir.

**Windows, birinci yol: Setup.exe**

1. `TechParkHunter-1.0.1-Setup.exe` dosyasını indir ve çalıştır. Yönetici izni istemez, kullanıcına kurulur. Varsayılan klasör `%LOCALAPPDATA%\Programs\TechParkHunter` yoludur.
2. Türkçe sihirbazı izle. Python 3.12, Python paketleri ve Playwright Chromium kurulum dosyasının içinde gelir. Kurulum internet istemez, uv ya da ayrı bir Python kurmaz ve konsol penceresi açmaz. Kurulum klasörü yaklaşık 560 MB yer kaplar.
3. Başlat menüsüne **TechParkHunter** kısayolu eklenir. Eski sürümden kalan **TechParkHunter kurulumunu onar** kısayolu ve `backend\.venv` klasörü güncellemede silinir. İstersen masaüstü kısayolu da seçebilirsin. Bitişte **TechParkHunter'ı aç** seçeneğini işaretleyip uygulamayı açabilirsin.
4. Dosya imzasız olduğu için SmartScreen "Windows bilgisayarınızı korudu" uyarısı çıkarsa **Ek bilgi > Yine de çalıştır** de.

Doğrulama: `Get-FileHash .\TechParkHunter-1.0.1-Setup.exe -Algorithm SHA256` çıktısını SHA256SUMS dosyasındaki değerle karşılaştır.

**Windows, ikinci yol: zip**

1. `TechParkHunter-1.0.1-windows.zip` dosyasını indir ve bir klasöre çıkar.
2. `Kur.cmd` dosyasına çift tıkla. uv yoksa resmî betikle kullanıcı dizinine kurulur, Python 3.12'yi uv indirir, Playwright Chromium iner. Başlat menüsüne ve masaüstüne **TechParkHunter** kısayolu eklenir.
3. SmartScreen ya da "Bilinmeyen yayıncı" uyarısı çıkarsa **Ek bilgi > Yine de çalıştır** de.
4. Klasörü kurulumdan sonra taşıma. Kısayollar o yolu gösterir. Taşırsan `Kur.cmd` dosyasını yeniden çalıştır.

Doğrulama: `Get-FileHash .\TechParkHunter-1.0.1-windows.zip -Algorithm SHA256` çıktısını SHA256SUMS dosyasındaki değerle karşılaştır.

**Linux**

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
sha256sum -c --ignore-missing TechParkHunter-1.0.1-SHA256SUMS.txt
tar xzf TechParkHunter-1.0.1-linux.tar.gz
cd TechParkHunter-1.0.1 && ./kur.sh
```

Uv zaten kuruluysa ilk satırı atla. Kurulum uygulama menüsüne ve varsa masaüstüne kısayol ekler. Önce değişiklikleri görmek için `bash scripts/local/install.sh --dry-run` kullanabilirsin. Uzak bir sunucuya dağıtım yapılmaz.

**İlk açılış**

1. **Uygulamayı aç**: Başlat menüsündeki, menüdeki veya masaüstündeki **TechParkHunter** kısayoluna bas. Arka uç yalnız `127.0.0.1` üzerinde açılır. Varsayılan port `8765`, doluysa sonraki boş porttur. Kayıt, şifre ve davet kodu gerekmez.
2. **Pencereyi kullan**: Chrome/Edge/Chromium ayrı uygulama penceresinde açılır. Pencere kapanınca başlatıcının açtığı arka uç durur. Normal tarayıcıya düşerse başlatıcı terminalini `Ctrl+C` ile kapat.
3. **Claude Desktop'a bağla**: uygulamadaki **Claude Desktop'a bağla** ekranından yerel bağlantıyı kur. Bu işlem `claude_desktop_config.json` dosyasına `techparkhunter` stdio MCP girdisini ekler, mevcut dosyayı önce yedekler ve diğer girdileri korur. Windows'ta bu dosya `%APPDATA%\Claude\claude_desktop_config.json` yoludur. Microsoft Store sürümünün klasörü farklıdır, uygulama onu kendisi bulur ve ekran gerçek yolu gösterir. Ardından Claude Desktop'u tamamen kapatıp yeniden aç. Uzak bağlayıcı URL'si ve OAuth gerekmez.
4. **Sağlayıcılar**: uygulamanın kendi yazı işleri için bir yapay zeka hesabı bağla.
   - Claude: **CLI / abonelik** seçip kendi bilgisayarında `claude setup-token` çıktısını yapıştır ya da console.anthropic.com API anahtarı gir.
   - OpenAI: platform.openai.com API anahtarı. Gemini: aistudio.google.com API anahtarı.
   - Anahtar bilgisayarındaki sır kasasında şifreli saklanır, bir daha gösterilmez. **Bağlantıyı dene** ile kontrol et.
5. **Hayat Belgesi**: kendini anlatan metni ve belgelerini `.md`, `.txt` ya da `.pdf` olarak yükle. CV ve ön yazı yalnız buradaki gerçekleri kullanır.
6. **Başvuran bilgileri**: ad, e-posta, şehir gibi form alanları ve CV başlığı buradan gelir.
7. **CV.pdf**: bugünkü CV'ni PDF olarak yükle. ATS temel puanı bu dosyadan hesaplanır, "puanı arttır" adımı bu temelin üstüne ekler. Yüklemezsen temel puan Hayat Belgesinin tamamından hesaplanır ve gerçek CV'ni temsil etmez.
8. **Arama Profili ve Arama planı**: ne aradığını düz metinle yaz: rol, şehir, uzaktan çalışma, deneyim, istemediğin şirketler. Aynı ekranda **Hazırla** arama planını üretir, istersen **Elle yaz**.
9. **Kaynaklar**: ilan kaynaklarını aç ya da kapat, e-posta iş alarmlarını kur. Kapalı kaynağın ilanları listelerde görünmez, kaynak açılınca geri gelir.

Kurulum ekranı bu adımları sırayla gösterir, kenar çubuğundaki **Kurulum** ile yeniden açılır. Kurulum, **Bugün** ekranında **Ara**'ya basıp ilerlemeyi görünce biter.

## 3. Claude Desktop ile örnek akış

| Sen | Claude |
|---|---|
| "Bugünkü en uygun 5 ilan" | Başlık, şirket ve `ATS 54 -> 71 mümkün` satırıyla listeler. |
| "Bu ilanın ATS'sini arttır" | Eklenebilir ve eksik becerileri söyler, CV'yi yazar ve kaydeder: `ATS 54 -> 71, eklenen: Docker`. Uygulama metni Hayat Belgesine göre kodla denetler, desteksiz cümleyi düşürür, PDF üretir. |
| "Başvuruya hazırla" | Başvuru adresini ve CV PDF bağlantısını verir. Sen sayfayı açıp formu doldurursun, Gönder'e basarsın, uygulamada **Başvurdum**'a basarsın. |
| "İzmir teknokentlerine e-posta taslağı" | Uygun firmaları bulur, her birine kısa taslak yazar ve **Onay bekleyenler**'e koyar. |
| "~/Belgeler/cv.pdf'i yükle" | Mevcut CV olarak yükler, ilanları yeniden puanlar. Hayat Belgesi dosyası ve başvuran bilgileri de böyle. |
| "Arama planına Ankara ve uzaktan ekle, sonra arama başlat" | Planı okur, değişikliği söyler, kaydeder, aramayı başlatır ve ilerlemeyi bildirir. Uygulama kapalıysa pencere açmadan başlatır. |

Claude uygulamadaki her şeyi kullanabilir: arama planı, arama, kaynaklar, ayarlar, kampanya taraması, taslaklar, başvuru durumları. Bağlanınca nasıl kullanacağını anlatan talimatı kendiliğinden alır. Kapalı olanlar: e-posta ve mesaj göndermek, gönderime onay vermek, API anahtarı ve parola gibi sırları yazmak, tüm veriyi dışa ya da içe aktarmak. Araçların listesi [docs/gelistirme.md](docs/gelistirme.md) dosyasında.

## 4. Günlük kullanım

- **Ara**: Bugün ekranındaki düğme. Toplama ve puanlama sen basınca başlar, ilerleme tek satırda görünür. **Durdur** ile kesersin.
- **İlan kartları**: puana göre sıralı. Kartta ATS puanı ve uygunsa ulaşılabilecek puan yazar. İlan detayında önce ve sonra puanı, eklenen ve eksik beceriler görünür.
- **Başvur**: ilan detayında. CV ve ön yazı hazırlanır, başvuru sayfası açılır. Formu sen doldurursun.
- **Başvurularım**: aşamalar başvuruldu, yanıt, mülakat, teklif, ret ve geri çekildi. Aşamayı elle değiştirirsin.
- **Teknokent kampanyası**: teknokent firma listeleri ve e-posta taslakları. Gönderim **Onay bekleyenler**'den senin onayınla olur. Günde en çok kaç mail gideceğini **Ayarlar > Günlük mail sınırı**'ndan sen belirlersin (varsayılan 10, en çok 500). Mailler arasında 1-2 dakika beklenir ve gönderim yalnız uygulama açıkken sürer. Taramada tahmin edilen firma siteleri firma adı, adres ve içerikle denetlenir. Doğrulanmamış sitenin e-postası kampanyaya girmez ve gönderilmez. **Kampanya > Doğrulanmamış siteler**'de siteyi onaylayabilir ya da doğrusunu elle girebilirsin.
- **Humanize**: Onay bekleyenler'deki mail taslağını, kendi eliyle yazılmış gibi duran sade bir Türkçeye çevirir. Taslakta **Humanize et**'e bas ya da birkaç taslak seçip toplu humanize et. Eski ve yeni metin yan yana gelir, **Kabul et** demeden taslak değişmez, **Geri al** önceki metne döner. İmza, konu, alıcı ve ek aynen kalır. Kendi yapay zeka sağlayıcın kullanılır; prompt'u **Ayarlar > Humanize**'dan düzenlersin, aynı yerde "Yeni taslakları otomatik humanize et" anahtarı var, varsayılan kapalıdır. Yeni metin taslak denetiminden geçer: Hayat Belgende olmayan bir iddia çıkarılır, firma bilgisinde doğrulanamayan bir ifade uyarı olarak gösterilir.

### Güvenlik kuralları

Bunlar kodla ve testle korunur:

- Gönder ve başvur düğmesine her zaman sen basarsın. Uygulama ve Claude hiçbir formu, e-postayı ya da mesajı kendiliğinden göndermez.
- Şifre ve TC numarası alanları doldurulmaz, kaydedilmez.
- Pazarlama ve bülten kutuları işaretlenmez. KVKK ve onay kutuları sana bırakılır.
- Aynı ilana ya da aynı firmaya daha önce başvurduysan uyarı çıkar.
- API anahtarları ve şifreler yapay zekaya gönderilmez, günlüğe yazılmaz.

## 5. Yerel veriler ve yedekleme

- Linux veri dizini: `~/.local/share/techparkhunter`. Windows veri dizini: `%APPDATA%\TechParkHunter`. `DATA_DIR` ile başka dizin seçilebilir. Gerçek çalışma adresi bu dizindeki `server.json` dosyasındadır.
- İsteğe bağlı ayarlar `backend/.env.example` içinde açıklanır. Temel kurulum için `.env` oluşturmak gerekmez.
- Sır kasası anahtarı ayarlanmamışsa veri dizinindeki `secret.key` dosyasında yalnız sahibinin okuyabildiği izinlerle üretilir. Bu dosyayı verilerle birlikte yedekle, kaybetme ve yeniden üretme.
- Yedek almadan önce uygulamayı kapat. Veri dizinini ve ana anahtarı güvenli, bilgisayar dışında bir yere yedekle. `backend/.env` kullanıyorsan onu da güvenle sakla. Sırları depoya ekleme veya asistana gönderme.
- Eski sunucudan önceden indirilmiş `data.tar.gz` yedeğini içeri almak için uygulama kapalıyken:

  ```bash
  cd backend
  uv run python ../scripts/local/import_server_backup.py /yol/data.tar.gz
  ```

  İşlem mevcut yerel veriyi önce zaman damgalı yedekler. İçe aktarma bir veri değişikliğidir, önce mevcut yedeğini doğrula. Uzak sunucuya bağlanmaz. Şifreli sırlar için eski ana anahtarı güvenle koru.

### Güncelleme ve kaldırma

- Windows güncelleme: yeni `Setup.exe` dosyasını çalıştır. Aynı klasöre kurar, veriler korunur.
- Windows kaldırma: Windows Ayarlar > Uygulamalar > TechParkHunter > Kaldır. Uygulama klasörü silinir, veriler `%APPDATA%\TechParkHunter` altında kalır. İstersen bu klasörü elle silebilirsin.
- Linux güncelleme: yeni sürüm paketini ayrı bir klasöre çıkar ve `./kur.sh` çalıştır. Veriler veri dizininde kaldığı için korunur.
- Linux kaldırma: kısayolları ve program klasörünü sil. Verilerini istersen veri dizinini ayrıca sil.
- Zip ile kurduysan güncelleme için yeni zip'i ayrı klasöre çıkarıp `Kur.cmd` çalıştır, kaldırmak için kısayolları ve klasörü sil.

## 6. Yapay zeka asistanına kurdurmak

Asistana yapıştırabileceğin istem:

```text
Bu repoyu oku ve AGENTS.md'ye uy. TechPark Hunter'ı bu bilgisayara release paketinden (Windows'ta Setup.exe, Linux'ta kur.sh) kurmama, masaüstü kısayolunu ve yerel Claude Desktop MCP bağlantısını doğrulamama yardım et. Uzak sunucuya bağlanma.
```

Asistan yerel bağımlılıkları kontrol eder ve çalıştıracağı komutun neyi değiştirdiğini açıklar. API anahtarını asistana verme, uygulamada kendin gir. Claude Desktop yapılandırmasını değiştirmeden ve yedek içeri aktarmadan önce onayını alır.

Asistan senin yerine başvuru göndermez, şifre veya API anahtarını sohbete yazmaz, sorulmadan hesap ayarı değiştirmez ve mevcut sır kasası anahtarını yeniden üretmez.

## 7. Geliştirme

| Dizin | İçerik |
|---|---|
| `backend/` | FastAPI sunucusu, Python 3.12, uv |
| `web/` | Expo web uygulaması, masaüstü |
| `scripts/local/` | Yerel kurulum, başlatıcı ve yedek içeri aktarma |
| `scripts/release/` | Sürüm paketleme ve duman testi |
| `docs/` | API sözleşmesi, tasarım ve geliştirme notları |

Kaynaktan kurulum. Linux:

```bash
make install-local
```

Bu komut web'i `--build-web` ile derler. Windows, Node.js 20+ gerekir:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\local\install.ps1 -BuildWeb
```

Yerelde çalıştırma, `make dev` ikisini birlikte başlatır:

```bash
cd backend && uv sync && uv run uvicorn app.main:app --reload --port 8000
cd web && npm install && npx expo start --web
```

Testler:

```bash
cd backend && uv run pytest -q
cd web && npx tsc --noEmit && npx jest
```

Sürüm yayını: `git tag v1.0.1 && git push origin v1.0.1`. `.github/workflows/release.yml` testleri ve Linux ile Windows duman testlerini çalıştırır, paketleri GitHub Release olarak yayınlar.

Ayrıntılar: [docs/api_contract.md](docs/api_contract.md), [docs/gelistirme.md](docs/gelistirme.md), [docs/design/2026-12-arayuz.md](docs/design/2026-12-arayuz.md).

## 8. Sorun giderme

- **"Sunucuya bağlanılıyor" yazısında kalıyor**: uygulamayı kısayoldan yeniden aç. Veri dizinindeki `server.json` gerçek adresi, `techparkhunter.log` başlangıç hatasını gösterir. Yerel adresin `/health` yolunu kontrol et.
- **Masaüstü kısayolu yok**: Linux'ta `./kur.sh`, Windows'ta `Kur.cmd` dosyasını yeniden çalıştır.
- **Uygulama açılmıyor (Setup.exe)**: Setup.exe'yi yeniden çalıştır, veriler korunur. `%APPDATA%\TechParkHunter\techparkhunter.err.log` dosyasına bak.
- **Kur.cmd ile bağımlılıklar kurulamadı**: internet bağlantını kontrol et, sonra `Kur.cmd` dosyasını yeniden çalıştır.
- **Windows'ta kısayol açılmıyor**: `%APPDATA%\TechParkHunter\techparkhunter.err.log` dosyasına bak.
- **"Betik çalıştırma devre dışı" hatası**: PowerShell betiğini elle değil `Kur.cmd` ile çalıştır.
- **Claude Desktop bağlanamıyor**: uygulamadaki bağlantı ekranından yapılandırma yolunu ve durumunu kontrol et. Claude Desktop'u tamamen kapatıp yeniden aç. Geçersiz JSON dosyası otomatik ezilmez, önce dosyayı yedekleyip düzelt.
- **ATS puanı artmıyor**: CV.pdf yüklü mü bak. Eksik beceri Hayat Belgende yoksa eklenmez, biliyorsan Hayat Belgene sen ekle.
- **Claude kullanım sınırı doldu**: abonelik sınırı açılana kadar uygulamanın yapay zeka işleri durur, mesajda açılış saati yazar. Bekle ya da Sağlayıcılar'dan başka bir sağlayıcı ekle.
- **Indeed sonuç vermiyor**: kaynak erişimi engellenmiş olabilir. Indeed iş alarmını e-postayla kur, Kaynaklar ekranı adımları gösterir.
