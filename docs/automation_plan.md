# Başvuru Otomasyonu — Tasarım

*Karar tarihi: 7 Aralık 2026*

## Amaç

Her gün iş ilanlarını (LinkedIn, Indeed, Kariyer.net, Youthall, RemoteOK, We Work
Remotely, Jobgether) ve teknopark firmalarını toplamak, her ilanı CV'ye göre
ATS mantığıyla puanlamak, uygun ilanlar için ilana özel CV ve form cevaplarını
hazırlamak ve başvuru formunu doldurup **son "Başvur" tıklamasını kullanıcıya
bırakmak**. Mailler sadece taslak olarak hazırlanır; gönderim arayüzdeki tek bir
butonla kullanıcı tarafından yapılır.

Yapay zeka API anahtarı kullanılmaz. Akıl yürütme Claude aboneliğiyle (Claude
Desktop / Claude Code) MCP üzerinden yapılır.

## Akış

```mermaid
flowchart LR
  S[Kaynaklar<br/>girişli tarayıcı profili + açık API/RSS] --> J[(ilanlar)]
  J --> A[ATS motoru<br/>kural tabanlı puan]
  A --> C[Claude: MCP<br/>değerlendirme, madde seçimi, cevaplar]
  C --> P[Başvuru paketi<br/>ilana özel CV PDF + cevaplar]
  P --> F[Form doldurucu<br/>görünür tarayıcı, Gönder'e basmaz]
  F --> U[Kullanıcı kontrol eder, Başvur'a basar]
  C --> D[Mail taslakları] --> B[Arayüz: seçilileri gönder]
```

## Değişmez kurallar (kodla garanti edilir)

1. **Yapay zeka mail gönderemez.** MCP sunucusunda gönderim aracı yoktur. Gönderim
   yalnızca arayüzdeki butondan, tekrar gönderim korumalarıyla yapılır.
2. **Yapay zeka başvuruyu gönderemez.** Form doldurucu "Submit / Başvuruyu gönder"
   gibi son adım butonlarına tıklamayı reddeden tek bir yardımcı üzerinden tıklar.
   Son adımda durur, pencere açık kalır.
3. **CV'de olmayan iddia üretilemez.** İlana özel CV, onaylı envanterdeki
   (`data/profile/cv_inventory.yaml`) maddelerin *seçimi ve sıralamasıdır*. Araçlar
   yalnızca envanterdeki madde kimliklerini kabul eder.
4. **Kimlik bilgileri yapay zekaya görünmez.** Şifreler GNOME Keyring'de, tarayıcı
   oturumları `data/browser_profile/` altında durur. Hiçbir araç çıktısı, log ya da
   veritabanı alanı bunları içermez. 2FA/CAPTCHA çıkarsa kullanıcı görünür
   pencerede tamamlar; CAPTCHA'ya otomasyon dokunmaz.
5. **Tercihler:** İstanbul'daki ilanlar ve i2i Systems elenir.

## ATS puanı

- **Kural tabanlı katman (`app/ats/`):** İlandaki becerileri eş anlamlılarıyla
  (`skills.yaml`) çıkarır, zorunlu / tercih sebebi bölümlerini ayırır, CV'nin
  kapsamasını hesaplar. Eleyici kurallar: İstanbul, yüksek deneyim yılı,
  kıdemli unvan, başka dil şartı, yalnızca belirli ülkede ikamet şartı.
- **Claude katmanı (MCP):** Gerekçe, kırmızı bayraklar ve "CV'de var ama ilanın
  terimiyle yazılmamış" önerileri. İlana özel CV bu önerilerle ilanın terimlerini
  (CV'de karşılığı olduğu sürece) kullanır.

## Fazlar

1. CV envanteri, ATS motoru, ilana özel CV PDF'i, ilan modeli, açık kaynaklar
   (RemoteOK, WWR), İlanlar sayfası.
2. Girişli tarayıcı profili (tek seferlik elle giriş), LinkedIn / Indeed /
   Kariyer.net / Youthall / Jobgether toplayıcıları, Ayarlar sayfası.
3. MCP sunucusu ve cevap bankası, form doldurucu (önce LinkedIn Easy Apply),
   taslak kuyruğu ve toplu gönderim, zamanlayıcı, gelen kutusu takibi.
