Windows kurulumu artık internetsiz. Python, bağımlılıklar ve Chromium Setup.exe'nin içinde geliyor.

## Kurulum

- **Windows 10/11**: `TechParkHunter-1.0.2-Setup.exe` indir ve çalıştır. Yönetici izni istemez, internet istemez. SmartScreen uyarısında **Ek bilgi > Yine de çalıştır** de. Zip ve `Kur.cmd` yolu da duruyor: `TechParkHunter-1.0.2-windows.zip` (bu yol bağımlılıkları hâlâ internetten kurar).
- **Linux**: `TechParkHunter-1.0.2-linux.tar.gz` indir, `tar xzf` ile çıkar, `./kur.sh` çalıştır. Önce `uv` gerekir: `curl -LsSf https://astral.sh/uv/install.sh | sh`.

Güncellemek için yeni Setup.exe dosyasını çalıştırman yeterli, veriler korunur.

## Neler değişti

- Setup.exe Python 3.12'yi, Python paketlerini ve Playwright Chromium headless shell'i içinde getirir. Kurulumda uv indirilmez, konsol penceresi açılmaz, internet gerekmez.
- 1.0.1'de bağımlılık kurulumu düştüğünde Setup.exe yine de başarılı görünüyordu ve uygulama açılmıyordu. Artık kurulum sonrası indirme adımı olmadığı için bu durum oluşmaz.
- Bazı Windows sürümlerinde uv'nin Python bağlantı klasörü "güvenilmeyen bağlama noktası" (hata 448) ile açılamıyordu. Gömülü Python bu klasörü kullanmaz.
- Claude Desktop bağlantısı gömülü Python'u doğrudan kullanır, PATH'te uv olsa da `uv run`'a düşmez.
- Microsoft Store sürümü Claude Desktop'un ayar klasörü bulunur. Önceden bağlantı Claude'un okumadığı dosyaya yazılıyordu.
- **Bağla** başarılı olduğunda ekran artık "Bağlı değil" yerine "Bağlı" gösterir.
- Güncellemede eski `backend\.venv` klasörü ve "kurulumunu onar" kısayolu silinir.

## Doğrulama

`TechParkHunter-1.0.2-SHA256SUMS.txt` ile: Linux `sha256sum -c TechParkHunter-1.0.2-SHA256SUMS.txt`, Windows `Get-FileHash TechParkHunter-1.0.2-Setup.exe`.
