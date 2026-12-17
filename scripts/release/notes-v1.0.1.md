Windows için tek dosyalık kurulum programı geldi. Ayrıca Türkçe karakter düzeltmesi ve günlük mail sınırı ayarı var.

## Kurulum

- **Windows 10/11**: `TechParkHunter-1.0.1-Setup.exe` indir ve çalıştır. Yönetici izni istemez. Bağımlılıklar kurulum sırasında indirilir, internet gerekir. SmartScreen uyarısında **Ek bilgi > Yine de çalıştır** de. Zip ve `Kur.cmd` yolu da duruyor: `TechParkHunter-1.0.1-windows.zip`.
- **Linux**: `TechParkHunter-1.0.1-linux.tar.gz` indir, `tar xzf` ile çıkar, `./kur.sh` çalıştır. Önce `uv` gerekir: `curl -LsSf https://astral.sh/uv/install.sh | sh`.

Güncellemek için yeni Setup.exe dosyasını çalıştırman yeterli, veriler korunur.

## Neler değişti

- Windows'ta Setup.exe ile tek tıkla kurulum, Başlat menüsünde kurulumu onarma kısayolu.
- Windows'ta Türkçe karakterler için UTF-8 düzeltmesi.
- Günlük mail sınırı artık Ayarlar'dan 0 ile 500 arasında seçilir.
- Ayarlar sayfasında "Eşikler ve limitler" ve Humanize bölümleri yeniden görünüyor.
- Windows kurulumu `kurulum.log` dosyasına günlük yazar. PowerShell 7'den başlatılınca uv kurulumunun düşmesi düzeldi.
- Windows'ta sunucu yedeğini içe aktarırken veritabanı dosyasının kilitli kalması düzeldi.

## Doğrulama

`TechParkHunter-1.0.1-SHA256SUMS.txt` ile: Linux `sha256sum -c TechParkHunter-1.0.1-SHA256SUMS.txt`, Windows `Get-FileHash TechParkHunter-1.0.1-Setup.exe`.
