# TechPark Hunter v2 — Başvuru Otomasyonu Planı

*Güncelleme: 7 Aralık 2026. Bu belge çalışan ajanlar için de şartnamedir.*

## Amaç

Tek kullanıcılık, kendi sunucusunda çalışan bir iş başvurusu asistanı. Her gün
ilanları ve teknokent firmalarını toplar, kişinin Hayat Belgesi ve Arama
Profiline göre değerlendirir, her uygun ilan için ilana özel CV, cover letter ve
form cevapları hazırlar, formu sunucudaki tarayıcıda doldurup son adımda durur.
Kullanıcı telefondan canlı görünümle kontrol edip "Başvur"a kendisi basar.
Mailler ve LinkedIn bağlantı istekleri onay kuyruğuna düşer, kullanıcı tek
tuşla toplu onaylar.

## İlke: tercih prompt'ta, güvenlik kodda

**Kodla garanti edilenler (prompt'la gevşetilemez):**
1. Otomasyon hiçbir formda son gönderim butonuna basmaz; tıklamalar tek bir
   güvenli yardımcıdan geçer. "Başvur" yalnızca kullanıcının canlı görünümdeki
   dokunuşuyla olur.
2. Mail, LinkedIn daveti ve mesajlar yalnızca kullanıcının onayıyla gider
   (onay kuyruğu). Günlük üst sınırlar ayarlanabilir (varsayılan 10 davet, 10 mail).
3. Şifre ve TC kimlik alanları otomasyon tarafından asla doldurulmaz.
4. Aynı ilana / şirkete / adrese ikinci kez başvurulmaz, yazılmaz.
5. Üretilen hiçbir metin (CV, cover letter, cevap) Hayat Belgesinde olmayan ya
   da onunla çelişen bir iddia içeremez. Doğrulayıcı her cümleyi belgedeki bir
   kaynağa bağlar; bağlanamayan cümle düzeltilir ya da silinir.
6. Sırlar (API anahtarları, şifreler, oturum çerezleri) şifreli saklanır;
   yapay zekaya, log'a, dışa aktarma dosyasına asla girmez.
7. Uygulama girişsiz kullanılamaz.

**Prompt'ta duranlar (kullanıcı uygulamada düz yazıyla düzenler):**
konum kuralları, maaş beklentisi, başlangıç durumu, hariç tutulan şirketler,
yazım tarzı, "ErgoSafe'i Şubat'tan itibaren geçmiş zamanla anlat" gibi notlar.
Kod içinde konum/kıdem kuralı kalmaz; kural tabanlı ATS yalnızca bir sinyaldir.

## Bileşenler

1. **Hayat Belgesi:** .md/.txt/.pdf yükleme; kişinin hayatı boyunca yaptığı her
   şey, portfolyo ve sosyal hesaplar. Yapay zeka belgedeki linkleri (GitHub,
   portfolyo, Medium) okuyup ekleme önerir; her ekleme onayla girer.
2. **Arama Profili (kalıcı prompt):** her yapay zeka işine eklenir. İlk içerik
   kullanıcının Claude Desktop özetindeki kurallardan gelir.
3. **Sağlayıcı katmanı:** Claude (API anahtarı ya da `claude setup-token` ile
   abonelik), OpenAI (API anahtarı ya da Codex CLI girişi), Gemini (AI Studio
   ücretsiz anahtarı ya da Gemini CLI). Varsayılan yok; ilk girişte kullanıcı
   ekler. İş bazında atama: değerlendirme, CV, cover letter, form cevapları,
   outreach, alarm kurulumu.
4. **Kaynaklar:** LinkedIn (girişli, normal Chrome, insan hızında; alarm
   mailleri Gmail'den okunur), Indeed, Kariyer.net, Youthall, Jobgether,
   RemoteOK, We Work Remotely. Teknokentler: Ankara ve batısındakiler (Ankara'da
   savunma/havacılık filtresi prompt'ta), İstanbul teknokentleri sadece uzaktan
   talebiyle. Secretcv eklenmez. İş alarmlarını otomasyon kurar, her alarm onayla.
5. **Değerlendirme:** kural tabanlı ATS sinyali her ilana; yapay zeka
   değerlendirmesi Ayarlar'daki eşiğin üstündekilere (puan, gerekçe, risk).
6. **Başvuru paketi:** her ilan için yeniden yazılan CV (tek sayfa, ATS dostu
   PDF), cover letter (ilan izin veriyorsa), form cevapları. Türk şirketine
   Türkçe, İngilizce ilana İngilizce. CV'ler sunucuda arşivlenir (bir CV
   ~40–60 KB; 1000 başvuru ~60 MB), telefonda son 10 PDF tutulur. Gönderilmemiş
   paketlerin CV'leri Ayarlar'daki süre sonunda silinir (varsayılan 30 gün).
7. **Yapay zeka kokusu önleme:** dış kaynaklardan toplanan insan yazımı örnek
   metinler sadece üslup için; yasaklı kalıp listesi (TR/EN); örneklerle
   fazla örtüşme kontrolü; takılan metin yeniden yazılır.
8. **Form doldurma ve canlı görünüm:** sunucuda sanal ekranda (Xvfb) normal
   Chrome, kalıcı profil. Doldurur, son adımda durur, telefona bildirim.
   Uygulama içi canlı görünüm (Chrome ekran akışı + dokunma/yazma iletimi);
   başvurunun gittiği algılanınca ilan "başvuruldu" olur.
9. **Outreach:** ilanın/şirketin İK'sını bulur (LinkedIn işe alım ekibi, şirket
   sayfasındaki İK unvanlılar, sitedeki İK maili; tahmini adres yok). Puanı
   eşiğin üstündeki ilanlarda bağlantı isteği + not ve cover letter'lı İK maili
   taslağı. LinkedIn limit uyarısında durur.
10. **Onay kuyruğu:** mail ve LinkedIn taslakları; düzenle, seç, toplu onayla.
11. **Gelen kutusu takibi (IMAP):** cevaplar, geri dönen mailler, iş alarmları.
12. **İçe/dışa aktarma:** Hayat Belgesi, Arama Profili, ayarlar (sırsız),
    başvuru geçmişi. İlk içe aktarma: mevcut başvuru geçmişi (Claude Desktop
    özetindeki tablo, basvuru_kaydi.md, teknopark outbox'ları).
13. **Arayüz (PWA):** mobil öncelikli, Android ve iPhone. Giriş, ilk kurulum
    sihirbazı, akış, ilan detayı, paket inceleme, canlı görünüm, onay kuyruğu,
    Hayat Belgesi, Arama Profili, sağlayıcılar, kaynaklar, ayarlar. Web Push
    bildirimleri. Tasarım: ui-ux-pro-max skill'i.
14. **MCP:** claude.ai'ye özel bağlayıcı olarak eklenebilen uzak MCP sunucusu
    (telefondaki Claude uygulamasından kullanılabilir). Gönderim/başvuru aracı yok.
15. **Kurulum:** tek kullanıcılık, herkes kendi sunucusuna kurar. README'de
    ayrıntılı adımlar: Oracle Cloud Always Free VM, Docker Compose, alan adı ve
    HTTPS, Netlify, isteğe bağlı Tailscale (LinkedIn trafiğini ev bağlantısından
    geçirmek için), yedekleme.

## Barındırma

- **Sunucu:** Oracle Cloud Always Free (ARM Ampere A1, 2 OCPU, 12 GB RAM, 200 GB disk;
  sınır Haziran 2026'da 4/24'ten düşürüldü). Ana bölge kayıtta seçilir ve sonradan
  değişmez; Türkiye bölgesi yok, Avrupa'dan (Frankfurt, Milano, Marsilya) seçilir.
  Docker Compose: API, zamanlayıcı/işçi, Chromium+Xvfb otomasyon servisi,
  Caddy (HTTPS). Veritabanı SQLite (tek kullanıcı) + günlük yedek. Not: Google
  Chrome'un Linux ARM64 sürümü yok; sunucuda Playwright'ın Chromium'u kullanılır.
- **Arayüz:** Netlify (PWA), API'ye HTTPS ile bağlanır.

## Ekip ve sıra

| Faz | Hat | Model / düşünme | Kapsam |
|---|---|---|---|
| 2 | `core-ai` | Opus / yüksek | Sağlayıcı katmanı, Arama Profili, Hayat Belgesi (yükleme, link zenginleştirme), doğrulayıcı, yapay zeka kokusu denetimi ve örnek havuzu |
| 2 | `sources` | Sonnet / yüksek | Toplayıcılar, Gmail alarm okuyucu, alarm kurulumu, teknokent listesi ve ayarları, ilgililik filtresi hatası |
| 2 | `platform` | Sonnet / orta | Giriş, şifreli sır kasası, ayarlar API'si, içe/dışa aktarma, geçmiş içe aktarma, Docker Compose, README |
| 2 | `ui` | Sonnet + ui-ux-pro-max / orta | PWA iskeleti, tasarım sistemi, tüm ekranlar (henüz hazır olmayan API'ler için sahte veri) |
| 3 | `apply` | Opus / en yüksek | Paket üretimi (CV, cover letter, cevaplar), form doldurucu, canlı görünüm, başvuru algılama |
| 3 | `outreach` | Sonnet / yüksek | İK bulma, davet ve mail taslakları, onay kuyruğu, limitli toplu gönderim, gelen kutusu takibi |
| 3 | `mcp` | Sonnet / orta | Uzak MCP bağlayıcısı (güvenli araçlar) |
| 4 | `deploy` | Sonnet / orta | Oracle sunucuya kurulum (kullanıcının hesabıyla), uçtan uca deneme |

Ortak kurallar: çalışanlar commit/push yapmaz (koordinatör inceleyip commit
eder), gerçek mail göndermez, gerçek formu göndermez, siteye giriş yapmaz,
gerçek veriyle değil kopyasıyla test eder, mevcut testleri yeşil tutar.
