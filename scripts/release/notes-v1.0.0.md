İlk sürüm. TechParkHunter artık kendi bilgisayarında çalışan bir masaüstü uygulaması: Linux ve Windows. Uzak sunucu, hesap, mobil uygulama ve tarayıcı eklentisi yok. Verilerin bilgisayarındaki uygulama veri dizininde kalır.

## Kurulum

- **Windows 10/11**: `TechParkHunter-1.0.0-windows.zip` indir, bir klasöre çıkar, `Kur.cmd`'ye çift tıkla. Başlat menüsünde ve masaüstünde **TechParkHunter** kısayolu oluşur.
- **Linux**: `TechParkHunter-1.0.0-linux.tar.gz` indir, `tar xzf` ile çıkar, `./kur.sh` çalıştır. Önce `uv` gerekir: `curl -LsSf https://astral.sh/uv/install.sh | sh`.

Node.js gerekmez, web arayüzü pakette derlenmiş gelir. Python 3.12'yi ve bağımlılıkları `uv` indirir. Ayrıntılar README'de.

## Neler var

- İlan toplama, kodla ATS puanı, Hayat Belgesine dayalı ilana özel CV ve ön yazı, başvuru paketi. Gönder düğmesine her zaman sen basarsın.
- Teknokent kampanyası: firma listeleri ve e-posta taslakları, onayın olmadan gitmez.
- **Humanize**: mail taslaklarını kendi eliyle yazılmış gibi sade Türkçeye çevirir. Eski ve yeni metin yan yana, Kabul et demeden değişmez, Geri al ile döner. İmza, konu, alıcı ve ek değişmez. Prompt Ayarlar'dan düzenlenir.
- Taslak denetimi: adayın iddiaları Hayat Belgesine, firma hakkındaki ifadeler firma kaydı ve web sitesine karşı denetlenir.
- Claude Desktop bağlantısı: yerel MCP, uygulamadaki her işlemi Claude'dan da yapabilirsin. Gönderme, onay ve sırlar kapalı.

## Doğrulama

`TechParkHunter-1.0.0-SHA256SUMS.txt` ile: Linux `sha256sum -c TechParkHunter-1.0.0-SHA256SUMS.txt`, Windows `Get-FileHash TechParkHunter-1.0.0-windows.zip`.
