# Ürün tasarımı önerisi

Bu belge, `2026-12-urun-arastirmasi.md` dosyasındaki bulgulara dayanıyor. Uygulamayı tek bir kişinin kurulumundan, gerçek kullanıcıların kaydolup kullanacağı bir ürüne çevirmeyi öneriyor. Kararlar bölüm 9'da, onay bekliyor.

## 1. Ürün ne yapar

Türkiye'de iş arayan yazılım ve mühendislik adayları için:

1. Kişiye uygun ilanları bulur: teknokent firmaları, Türk ve global şirketlerin kariyer sayfaları, uzaktan iş siteleri ve kullanıcının kendi iş alarmı e-postaları.
2. Her ilan için kullanıcının gerçek geçmişinden bir başvuru hazırlar: CV, gerekiyorsa ön yazı ve form cevapları.
3. Başvuruyu hızlandırır. Formu doldurur ya da e-postayı hazırlar. **Gönder'e her zaman kullanıcı basar.**
4. Başvuruları ve yanıtları tek yerde takip eder.

Rakiplerden farkı: Türkiye'yi kapsıyor (rakiplerin ilan eşleştirmesi kapsamıyor), teknokent firmalarını ve e-postayla başvuruyu birinci sınıf kanal sayıyor, uydurma denetimini ürünün merkezine koyuyor.

## 2. İlkeler

Bu ilkeler koda gömülür, ayarla kapatılamaz.

- **Gönderen kullanıcıdır.** Form doldurulur, mail hazırlanır, son tıklama kullanıcınındır. Tek istisna LinkedIn Easy Apply modudur (bölüm 9, karar 3): orada da her başvuru için kullanıcının açık onayı gerekir.
- **Uydurma yok.** Her cümle kullanıcının Hayat Belgesi'ne dayanır. Kaynağı olmayan soru boş kalır ve işaretlenir.
- **Az ama doğru.** Eşleşme eşiği ve günlük öneri sınırı var. Ürün kullanıcıyı toplu başvuruya itmez.
- **Platform kurallarına uyum.** Oturum açarak kazıma yok. LinkedIn'de yalnızca kullanıcının açtığı Easy Apply modu çalışır, her başvuru onayla gönderilir. Herkese açık API'ler, kullanıcının kendi e-postaları ve kullanıcının kendi tarayıcısı kullanılır.
- **Veri kullanıcınındır.** Dışa aktarma ve hesabı tamamen silme her zaman mümkün. Sırlar şifreli tutulur ve yapay zekaya gitmez.

## 3. Mimari

```mermaid
flowchart LR
  subgraph Kaynaklar
    ATS[ATS açık API'leri<br/>Greenhouse, Lever, Ashby, Workable...]
    TK[Teknokent firmaları<br/>kariyer sayfası izleme]
    RM[Uzaktan iş siteleri<br/>RSS / API]
    IN[Kullanıcının iş alarmı mailleri<br/>kişisel gelen adresi]
    SV[İlanı kaydet<br/>paylaş menüsü / eklenti]
  end
  subgraph Sunucu
    IDX[(Ortak ilan dizini)]
    MATCH[Kişiye göre eşleştirme<br/>kurallar, benzerlik, yapay zeka]
    DOC[Başvuru paketi<br/>CV, ön yazı, cevaplar, uydurma denetimi]
    API[API + kimlik]
    DB[(Postgres<br/>kullanıcıya göre ayrılmış veri)]
    MAIL[Giden mail<br/>kullanıcının kendi adresinden]
  end
  subgraph İstemciler
    AND[Android uygulaması<br/>uygulama içi tarayıcı + doldurma motoru]
    IOS[iPhone uygulaması<br/>Safari uzantısı + doldurma motoru]
    EXT[Masaüstü eklentisi<br/>Chrome, Edge, Firefox]
    WEB[Web paneli]
    MCP[Claude bağlayıcısı]
  end
  ATS --> IDX
  TK --> IDX
  RM --> IDX
  IN --> IDX
  SV --> IDX
  IDX --> MATCH --> DOC
  API --- DB
  DOC --> API
  MAIL --- API
  API --- AND
  API --- IOS
  API --- EXT
  API --- WEB
  API --- MCP
```

### 3.1 Sunucu
- **FastAPI kalıyor.** Bugünkü kodun çoğu yeniden kullanılır: yapay zeka sağlayıcıları, uydurma denetimi, CV üretimi ve MCP.
- **SQLite yerine Postgres.** Her kullanıcı verisi tablosunda `user_id` olur. Erişim katmanı her sorguyu kullanıcıya göre filtreler. Bir kullanıcının diğerinin verisini göremediği testlerle kanıtlanır.
- **Kimlik.** E-posta ve şifre, e-posta doğrulaması ve şifre sıfırlama. Google ve Apple ile giriş, mobilde yerel SDK'larla sonra eklenir.
- **Sırlar.** Kullanıcının yapay zeka anahtarları ve mail bağlantı belirteçleri kullanıcı başına şifrelenir.
- **İş kuyruğu.** Toplama, eşleştirme ve belge üretimi arka plan işçilerinde çalışır. Kuyruk Postgres üzerinde olur, ek servis gerekmez.
- **Dosya deposu.** CV ve ön yazı PDF'leri S3 uyumlu depoda tutulur. Saklama kuralları bugünkü gibi çalışır.

### 3.2 Ortak ilan dizini ve eşleştirme
- **Ortak dizin.** İlanlar bir kez toplanır, bütün kullanıcılar için eşleştirilir. Kaynaklar:
  - **ATS açık API'leri.** Firma listesindeki şirketlerin hangi ATS'i kullandığı, kariyer sayfaları taranarak otomatik bulunur.
  - **Teknokent kariyer sayfaları.** Sayfa değişiklikleri izlenir. Yeni ilan metni yapay zekayla yapılandırılır.
  - **Uzaktan iş siteleri.** RemoteOK ve WWR bugün var. Resmi akışı olan siteler eklenir.
- **Kişisel kaynaklar:**
  - **İş alarmı e-postaları.** Kullanıcı LinkedIn, Indeed, Kariyer.net ve Youthall alarmlarını kendisine verilen gelen adresine yönlendirir. Bugünkü alarm ayrıştırıcısı burada kullanılır.
  - **"İlanı kaydet".** Paylaş menüsünden ya da eklentiden gelen ilanlar.
- **Eşleştirme üç aşamalı,** maliyet bu yüzden ilan sayısıyla değil kullanıcı başına öneri sayısıyla büyür:
  1. Yapılandırılmış kurallar: konum, uzaktan çalışma, maaş, hariç tutulan firmalar ve sektörler. Arama Profili'nin serbest metni de korunur.
  2. Benzerlik sıralaması.
  3. Yalnızca en iyi N ilan için yapay zeka değerlendirmesi.

### 3.3 Doldurma motoru (tek kod, üç yer)
TypeScript ile yazılmış tek bir paket. Aynı kod üç yerde çalışır:
- Masaüstü eklentisi (WXT ile Chrome, Edge, Firefox).
- iPhone Safari uzantısı.
- Android uygulamasının içindeki tarayıcı. Burada AndroidX `addDocumentStartJavaScript` kullanılır, böylece kod iframe içindeki formlara da ulaşır.

Motorun parçaları:
- **Adaptörler.** Greenhouse, Lever, Ashby, Workable, SmartRecruiters, Workday, Kariyer.net, Youthall, LinkedIn Easy Apply. Easy Apply yalnızca kullanıcı başlatırsa doldurulur.
- **Genel form eşleme.** Firmanın kendi formu için. Taramada teknokent kariyer sayfalarının beşte birinde kendi CV formu çıktı.
- **Bilinmeyen sorular.** Sunucuya gider, cevap yalnızca Hayat Belgesi'nden üretilir. Cevap üretilemezse soru boş kalır ve sarıyla işaretlenir.
- **Dosya ekleme.** CV ve ön yazı PDF'i dosya alanına konur.
- **Kayıtlı cevaplar.** Kullanıcının düzelttiği cevaplar saklanır ve sonraki formlarda kullanılır.
- **Gönder gözlenir, tıklanmaz.** Kullanıcı Gönder'e bastığında başvuru otomatik kaydedilir ve takip başlar.
- **Testler.** Gerçek formların kaydedilmiş kopyalarıyla yazılır. Gönder'e hiçbir kod yolunun dokunmadığı bugünkü gibi bir tarama testiyle kanıtlanır.

### 3.4 E-postayla başvuru
Teknokent firmalarında en yaygın kanal bu (taramada kariyer sayfalarının üçte ikisinde e-posta adresi var).
- **Gönderim.** Mail kullanıcının kendi hesabından gider: Gmail için `gmail.send`, Outlook için Microsoft Graph. Uygulama şifresi gerekmez.
- **Koruma.** Onay kuyruğu, günlük sınır ve aynı firmaya ikinci kez yazmama kuralı korunur. Kötüye kullanımı (spam) engellemek için hesap başına sert üst sınır konur.
- **Adres bulma.** İK adresi bulunur, tahmin edilmez (bugünkü kural).
- **Yanıt takibi.** İlk sürümde kullanıcı yanıtları gelen adresine yönlendirir ya da durumu kendisi işaretler. Gmail'i okumak, Google'ın yıllık güvenlik değerlendirmesini gerektiren kısıtlı kapsamlara girdiği için sonraya kalır.

### 3.5 Mobil
- **Android.** Akış, ilan detayı, paket inceleme, uygulama içi tarayıcıda başvuru, paylaş menüsü, takip ve bildirimler. "Google ile giriş" gerektiren sitelerde Chrome'a geçilir. Cevaplar kopyalanabilir bir panelde gösterilir.
- **iPhone.** Aynı uygulama ve Safari uzantısı.
- **Kalkacaklar.** Sunucu tarayıcısı, canlı ekran akışı ve uzaktan giriş ekranları kalkar.

### 3.6 LinkedIn
- **Otomatik gönderim kalkar.** Bağlantı daveti ve mesaj otomatik gönderilmez. Uygulama notu hazırlar ve profili açar, kullanıcı kendisi gönderir.
- **Kazıma yok.** Oturum açarak LinkedIn kazınmaz. LinkedIn ilanları iş alarmı e-postalarından ve "ilanı kaydet"ten gelir.

## 4. Kullanıcı akışları

**İlk açılış (10 dakikadan kısa):**
1. Kayıt olur.
2. CV yükler. Hayat Belgesi taslağı CV'den çıkarılır, kullanıcı düzeltip onaylar.
3. Arama tercihlerini seçer: rol, şehirler, uzaktan, maaş, hariç tutulacak firmalar.
4. Yapay zeka hesabını bağlar ya da ücretsiz krediyle başlar.
5. İş alarmı yönlendirmesini kurar. Adım adım rehber verilir ve Gmail'in doğrulama bağlantısı uygulamada görünür.

**Günlük:**
1. Bildirim gelir: "Bugün 4 uygun ilan".
2. Kullanıcı ilanı açar, neden uygun olduğunu ve hazır paketi görür.
3. "Başvur"a dokunur.
   - Form ilanıysa uygulama içi tarayıcı açılır, form doldurulmuş gelir. Kullanıcı kontrol edip gönderir.
   - E-posta ilanıysa taslak açılır. Kullanıcı onaylar, mail sıraya girer.
4. Gönderim algılanır ve başvuru takip listesine düşer.

**Takip:** Başvurular aşamalara göre listelenir: başvuruldu, yanıt geldi, mülakat, teklif, ret. Hatırlatmalar ve takip maili taslakları da buradan gelir.

## 5. Bugünkü koddan neler kalıyor

| Parça | Durum |
|---|---|
| Yapay zeka sağlayıcıları, görev bazlı model, öneri kataloğu | Kalır, kullanıcı başına olur |
| Uydurma denetimi, yapay zeka dili denetimi, stil örnekleri | Kalır, ürünün çekirdeği |
| CV üretimi ve tek sayfa PDF | Kalır |
| Paket üretimi (CV, ön yazı, cevaplar) | Kalır, motorun veri kaynağı olur |
| Teknokent toplayıcıları ve firma veritabanı | Kalır, ortak dizine akar |
| İş alarmı ayrıştırıcısı | Kalır, IMAP yerine gelen adresinden beslenir |
| Onay kuyruğu, günlük sınırlar, aynı firmaya ikinci kez yazmama kuralı | Kalır |
| MCP bağlayıcısı | Kalır, kullanıcı başına olur |
| Expo mobil ve web istemci | Kalır, ekranlar yeni akışa göre yeniden tasarlanır |
| Sunucu tarayıcısı, canlı ekran, uzaktan giriş, çerez aktarımı | Kalkar (Android uygulama içi tarayıcı hazır olunca) |
| Oturum açarak LinkedIn, Indeed ve Kariyer.net toplayıcıları | Kalkar |
| LinkedIn davet gönderici | Kalkar, yerine not hazırlama gelir |
| Tek şifreli giriş, SQLite | Yerini hesaplara ve Postgres'e bırakır |

## 6. Yol haritası

Her fazın sonunda çalışan ve test edilmiş bir çıktı var. Tuna her fazda ilk kullanıcı olarak gerçek veriyle dener.

| Faz | Çıktı | Doğrulama |
|---|---|---|
| A. Çok kullanıcılı çekirdek | Hesaplar, Postgres, kullanıcıya göre ayrılmış veri, şifreli sırlar, Tuna'nın verisinin taşınması | Veri yalıtımı testleri, taşıma sonrası bütün özelliklerin Tuna hesabında çalışması |
| B. Doldurma motoru + Android uygulama içi tarayıcı | Motor paketi, adaptörler, iframe enjeksiyonu yapan yerel modül, paylaş menüsü, gönderim algılama | Kaydedilmiş gerçek formlarda doldurma testleri, Gönder'e dokunulmadığının taranması, telefonda uçtan uca deneme |
| C. Masaüstü eklentisi | Chrome, Edge ve Firefox eklentisi, aynı motor | Aynı form testleri, gerçek sitede deneme |
| D. Ortak ilan dizini | ATS bulma, ATS akışları, kariyer sayfası izleme, gelen e-posta adresi, üç aşamalı eşleştirme | Kaynak başına ilan sayıları, eşleştirme kalitesinin Tuna'nın geçmiş başvurularıyla karşılaştırılması |
| E. E-posta | Gmail ve Outlook ile gönderim, Google OAuth doğrulaması, takip | Gerçek gönderim (Tuna'nın onayıyla), sınır ve tekrar testleri |
| F. iPhone | iOS derlemesi ve Safari uzantısı | TestFlight'ta gerçek cihaz denemesi |
| G. Kapalı beta | KVKK metinleri, gizlilik politikası, kullanım koşulları, Play kapalı testi | Google Play'in yeni kişisel hesaplar için şartı: en az 12 test kullanıcısı, kesintisiz 14 gün |

Sıralama gerekçesi: Bugünkü en büyük acı başvuru anı (A ve B). Masaüstü eklentisi aynı motoru kullandığı için ucuz (C). İlan dizini ve e-posta ürünü çok kullanıcılı hale getirir (D ve E). iPhone ve mağaza en sonda, çünkü ek hesap, cihaz ve onay süreçleri gerektiriyor.

## 7. Dış gereksinimler

- **Alan adı.** sslip.io bir ürün için yetmez. Gelen e-posta adresi, Google OAuth marka doğrulaması (doğrulanmış alan adında ana sayfa ve gizlilik politikası) ve mağaza sayfaları için gerekli.
- **Google OAuth doğrulaması.** `gmail.send` "sensitive" bir kapsam. Doğrulama süreci, ana sayfa ve gizlilik politikası ister.
- **Google Play geliştirici hesabı.** Yeni kişisel hesaplarda yayından önce 12 kişilik, 14 günlük kapalı test şart.
- **Apple Developer Program.** iPhone için gerekli.
- **KVKK.** Aydınlatma metni, açık rıza, yurt dışına aktarım ve VERBIS yükümlülüğü canlıya çıkmadan önce bir hukukçuyla netleştirilmeli.

## 8. Riskler

- **Form çeşitliliği.** Genel doldurma bazı formlarda yarım kalır. Önlem: kayıtlı cevaplar, yarım kalan alanların açıkça gösterilmesi ve hata raporundan adaptör önceliği belirlemek.
- **LinkedIn.** Easy Apply doldurma, sözleşmenin eklenti maddesine göre gri alanda. Önlem: yalnızca kullanıcı başlatınca, kazıma ve gezinme olmadan çalışır. Kapatılabilir.
- **E-posta kötüye kullanımı.** Ürün spam aracına dönüşmemeli. Önlem: sert günlük sınır, firma başına tek mail, yalnızca eşik üstü ilanlar ve sorunlu hesabın gönderiminin durdurulması.
- **Yapay zeka maliyeti.** Önlem: üç aşamalı eşleştirme, görev bazlı ucuz modeller, kullanıcının kendi hesabını bağlaması.
- **Tek sunucu.** Beta için Oracle yeter. Kullanıcı sayısı artınca ücretli bir sunucuya taşıma planlanır.

## 9. Kararlar (kullanıcı, 8 Aralık 2026)

1. **Hedef kitle:** yazılım ve mühendislik adayları.
2. **Gönder:** Gönder'e her zaman kullanıcı basar.
3. **LinkedIn Easy Apply:** Ayarla açılan bir mod. Açıkken motor bütün adımları doldurur ve "Bu haliyle başvuruyorum" diye bir onay ister: uygulama içinde bildirim kartı ya da toast, masaüstünde tarayıcı bildirimi. Kullanıcı onaylarsa motor Gönder'e basar. Onay tek başvuru içindir. Onaydan sonra formda bir şey değişirse onay geçersiz olur. Toplu onay yoktur. Hız ve günlük sınır uygulanır, çünkü LinkedIn sözleşmesi otomasyonu yasaklıyor ve hesap kısıtlanabilir.
4. **Platformlar:** Android ve masaüstü. Web paneli ve iPhone yok. Masaüstünde yönetim ekranları eklentinin yan panelinde yer alır. Bugünkü web arayüzü, eklenti onun yerini alana kadar dokunulmadan kalır.
5. **Yapay zeka:** Her kullanıcı kendi ücretli hesabını bağlar. Ortak kota ve ödeme sistemi yok.
6. **İsim:** TechPark Hunter.
7. **Mevcut sistem:** Tuna'nın kurulumu ilk hesap olarak taşınır. Sunucu tarayıcısı, Android uygulama içi tarayıcı hazır olunca kalkar.
8. **Kullanıcılar:** Yalnızca Tuna ve arkadaşları kullanır.

### Bu kararların tasarıma etkisi
- **Kayıt:** Davetle olur. Yönetici davet kodu üretir. Mağaza yayını yok. APK bugünkü gibi sunucudan indirilir. Masaüstü eklentisi listelenmemiş (unlisted) mağaza kaydıyla dağıtılır.
- **Veritabanı:** Bu ölçekte Postgres gerekmiyor. Her kullanıcının ayrı bir SQLite dosyası ve veri dizini olur. Yalıtım dosya düzeyinde sağlanır, unutulmuş bir süzgeç veri sızdıramaz. Hesap silmek dizini silmek demek. Kullanıcı sayısı büyürse Postgres'e geçilir.
- **Hukuk:** Ticari yayın olmadığı için KVKK süreci ve mağaza politikaları şimdilik gerekmiyor. Her kullanıcının verisi yine ayrı ve şifreli tutulur. Dışa aktarma ve hesap silme yine sunulur.
- **Faz F (iPhone) ve Faz G (mağaza) yol haritasından çıktı.**
- **E-posta:** Davetli küçük bir grupta uygulama şifresiyle IMAP/SMTP kabul edilebilir. Her kullanıcı kendi şifresini girer, şifre kullanıcı başına şifreli tutulur. Gmail OAuth ve kişisel gelen adresi Faz E'de yeniden değerlendirilir.
