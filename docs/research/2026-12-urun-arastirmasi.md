# İş başvurusu otomasyonu: piyasa ve teknik araştırma

Tarih: 8 Aralık 2026. Amaç: TechPark Hunter'ı tek kişilik kurulumdan gerçek kullanıcıların kullanacağı bir ürüne çevirmeden önce, bu işi yapan ürünlerin nasıl çalıştığını, hangi tekniklerin dayandığını ve Türkiye'de başvuruların gerçekte nereden yapıldığını öğrenmek.

Yöntem: rakiplerin kendi yardım sayfaları ve belgeleri, platformların resmi belgeleri ve kullanım koşulları, açık kaynak projeler, bağımsız karşılaştırmalar. Ayrıca kendi veritabanımızdaki 1491 teknokent firmasının web sitelerini tarayarak bu firmaların başvuruyu hangi kanaldan aldığını ölçtük (bölüm 5). Bağımsız karşılaştırma yazılarının çoğu bir rakip ürünün blogu, bu yüzden sayılarını yön gösterici kabul ettik, kesin bilgi olarak değil.

## 1. Piyasadaki ürünler üç farklı iş yapıyor

| Model | Örnekler | Gönder'e kim basar | Nerede çalışır |
|---|---|---|---|
| Doldurma eklentisi | Simplify Copilot, Jobright, Huntr, Careerflow | Kullanıcı | Kullanıcının kendi tarayıcısı |
| Bulut ajan | Simplify Autopilot, JobCopilot, LoopCV, AIApply, LazyApply | Ürün | Şirketin sunucusu ya da kullanıcının tarayıcısında bot |
| Takip ve belge araçları | Teal, Huntr, Jobscan | Kullanıcı | Web + "ilanı kaydet" eklentisi |

Öne çıkan ayrıntılar:

- **Simplify Copilot** ücretsiz bir tarayıcı eklentisi. Profilden formu doldurur, kontrol edip göndermek kullanıcıya kalır. 100'den fazla iş sitesi ve ATS destekliyor (Workday, Greenhouse, Lever, iCIMS, Taleo, SmartRecruiters). Bağımsız testlere göre Greenhouse, Lever ve Ashby'de alanların yaklaşık %85-90'ını doğru dolduruyor, Workday'de bu oran %70'e, iCIMS ve Taleo'da %40-50'ye düşüyor.
- **Simplify Autopilot** başvuruyu kendisi gönderiyor ama yalnızca desteklediği ATS'lerde (Workday, Greenhouse, Ashby, Workable, Recruitee, Rippling). LinkedIn Easy Apply ve Indeed'de çalışmıyor. Profilde cevabı olmayan zorunlu bir soru çıkarsa uydurmak yerine başvuruyu bilerek yarıda bırakıyor. Başarısız başvuru kredi yemiyor. Haftada 100 başvuru hakkı, Simplify+ aylık 39.99 dolar.
- **Simplify e-posta vekili.** Autopilot her kullanıcı için ortak bir alan adında (letterfern.com) bir başvuru adresi açıyor. Başvuru sitelerinin yolladığı tek kullanımlık doğrulama kodlarını bu adresten okuyor, diğer mailleri kullanıcının asıl adresine iletiyor. Gmail bağlamak gerekmiyor. Gmail bağlantısı ise ayrı bir özellik: işe alımcı yazışmalarını başvuruyla eşleştiriyor ve durum güncellemesini kullanıcıya **öneriyor**.
- **Simplify iPhone.** Uygulamayla birlikte bir Safari uzantısı geliyor. Kullanıcı formu Safari'de açıyor, uzantı dolduruyor, kullanıcı gönderiyor. Yardım sayfası bunun başka bir uygulamanın içindeki gömülü tarayıcıda çalışmadığını açıkça yazıyor.
- **Simplify ilan eşleştirmesi Türkiye'yi kapsamıyor.** Kapsanan ülkeler: ABD, Kanada, İngiltere, Avustralya, Fransa, Almanya, Hindistan, İrlanda, İtalya, İspanya. Rakiplerin neredeyse hepsi ABD odaklı.
- **LoopCV** işe alımcının adresini bulup kişiselleştirilmiş mail atıyor. Açılma ve yanıt oranlarını ölçüyor, farklı CV sürümlerini karşılaştırıyor. Bizim İK maili akışımıza en yakın ürün bu.
- **Huntr ve Teal** "ilanı kaydet" eklentisiyle her siteden tek tıkla ilan topluyor, kanban panosunda takip ettiriyor.
- **Youthall** kendi platformunda yapay zekayla eşleştirme yapıyor ve bunu aylık kredi olarak satıyor (20/40/100).
- **Açık kaynak tarafı:** AIHawk (32.8 bin yıldız) kullanıcının seçtiği ilanlarda şirketin formunu gerçek bir Firefox'ta doldurup gönderiyor ve her sayfanın ekran görüntüsünü saklıyor. JobSpy (5 bin yıldız) LinkedIn, Indeed ve Glassdoor'u kazıyor, engellenmemek için proxy öneriyor. job_app_filler, Workday için açık kaynak bir eklenti. Cevapları yalnızca tarayıcıda tutuyor ve kullanıcı bir alanı düzelttikçe öğreniyor. Skyvern (23.6 bin yıldız) genel amaçlı bir yapay zeka tarayıcı ajanı. Form doldurma gibi yazma işlerinde WebBench'te %64.4 başarı alıyor. Bulut sürümü bot korumasını aşmak için proxy ağı ve CAPTCHA çözücüyle satılıyor.

**Çıkarım.** Kalıcı ürünler başvuruyu kullanıcının kendi tarayıcısında, kendi oturumu ve kendi IP adresiyle dolduruyor. Sunucudan gönderen ürünler ya yalnızca herkese açık ATS formlarıyla sınırlı kalıyor (Simplify Autopilot) ya da bot korumasını aşmak için proxy ve CAPTCHA çözücüye para harcıyor (Skyvern Cloud). Bizim kurduğumuz yapı, yani sunucu tarayıcısı ve telefona canlı ekran akışı, piyasada yaygın değil. Yaşadığımız sorunlar da bu yapıdan çıktı: Indeed'in veri merkezi IP'sini güvenlik kontrolünde durdurması, giriş zorluğu, tek tarayıcı kilidi ve "meşgul" hatası.

## 2. İşe alımcı tarafında ne değişti

- LinkedIn'e dakikada yaklaşık 11.000 başvuru geliyor. Bu sayı bir yılda %45 arttı ve artışın büyük kısmı yapay zekayla yapılan başvurulardan geliyor (LinkedIn verisi, NYT ve eWeek üzerinden).
- Greenhouse'un 3 Aralık 2026'da yayımlanan anketine göre İngiltere ve İrlanda'daki işverenlerin %89'u, sahte ya da yapay zeka üretimi gibi göründüğü için gerçek adayları reddettiğini düşünüyor (Fast Company).
- NACE'in 2026 anketinde işverenlerin %43.4'ü yapay zeka üretimi başvuru tespit ettiğini söylüyor. İşe alımcıların saydığı iki işaret başvurunun hızı ve ilanla ilgisi.
- ATS'ler başvuru seli için savunma ekliyor. Ashby her başvuruyu işe alımcının belirlediği ölçütlere göre kanıt göstererek değerlendiriyor. Greenhouse'un CEO'su bu durumu "AI doom loop" diye adlandırıyor.
- LinkedIn Kullanıcı Sözleşmesi 8.2, siteyi kazımak için yazılım, betik, bot ve **tarayıcı eklentisi** kullanmayı ve izinsiz otomatik erişimi yasaklıyor. Easy Apply'ın yayımlanmamış bir günlük sınırı var ve hızlı başvuruda geçici duraklatma uyguluyor.
- Simplify'daki bir işe alımcının ölçütü: "Bunu ben gönderir miydim?" Uyarlama, doğru olanı yeniden sıralayıp yeniden ifade etmeli. Beceri, unvan ya da sayı eklememeli.

**Çıkarım.** Hacim artık işe yaramıyor. Yalnızca gerçekten uygun ilanlara başvuran, uydurmayan ve kalıp gibi okunmayan başvurular öne çıkıyor. Bizim Hayat Belgesi'ne dayalı doğrulayıcımız ve yapay zeka dili denetimimiz bu yüzden ürünün özü olmalı, yan özellik değil.

## 3. Form doldurma: nerede çalışmalı

### Masaüstü
Sektörün standardı tarayıcı eklentisi. WXT gibi araçlar tek kod tabanından Chrome, Edge, Firefox ve Safari eklentisi üretiyor. Eklenti sayfadaki iframe'lere de girebiliyor, kullanıcının oturumunu kullanıyor ve bot korumasına takılmıyor, çünkü trafik zaten kullanıcının kendisinden geliyor.

### iPhone
Safari Web Extension uygulamayla birlikte dağıtılabiliyor. Simplify bunu yapıyor. Expo tarafında `expo-apple-targets` eklentisi Safari uzantısı hedefini destekliyor (Xcode 16, Expo SDK 53 ve üstü gerekiyor). Bunun için Apple geliştirici hesabı ve macOS'te derleme (yerelde ya da EAS bulutunda) şart.

### Android
Android'deki Chrome eklenti desteklemiyor. Seçenekler:

1. **Uygulama içi tarayıcı (WebView) ve enjekte edilen doldurma kodu.** `react-native-webview` Android'de kodu yalnızca ana sayfaya enjekte edebiliyor, belgesi bunu "mandatory for Android" diye yazıyor. ATS formları çoğu zaman iframe içinde. AndroidX'teki `WebViewCompat.addDocumentStartJavaScript` ise kodu, izin verilen kökenle eşleşen **her** frame'de sayfa yüklenmeye başlarken çalıştırıyor. Küçük bir yerel modülle bu sorun çözülür.
2. **Google ile giriş kısıtı.** Google'ın OAuth politikası, OAuth isteğini geliştiricinin denetlediği gömülü bir tarayıcıya yönlendirmeyi yasaklıyor. Yani uygulama içi tarayıcıda "Google ile giriş" çalışmaz. E-posta ve şifreyle giriş çalışır. Google girişi isteyen sitelerde kullanıcıyı Chrome'a göndermek ve cevapları kopyalanabilir biçimde göstermek gerekir.
3. **Android otomatik doldurma servisi.** Chrome 135'ten (Nisan 2025) beri Chrome üçüncü taraf doldurma servislerine izin veriyor. Kullanıcının bunu Chrome ayarlarından "Autofill using another service" seçeneğiyle açması gerekiyor. Ancak Android'de aynı anda tek bir tercihli servis olabiliyor, bu da kullanıcının şifre yöneticisiyle çakışıyor. Üstelik dosya yükleme ve özel açılır menüler bu yolla doldurulamıyor. Ana yol olarak uygun değil.
4. **Firefox for Android** tam eklenti destekliyor. İleri kullanıcılar için ek bir yol olabilir.
5. **Paylaş menüsü.** Kullanıcı ilanı LinkedIn uygulamasında ya da Chrome'da görür, "Paylaş"tan bizim uygulamayı seçer. İlan uygulama içi tarayıcıda doldurulmuş olarak açılır. Bu akış Android'de doğal ve ToS açısından temiz.

### Sunucuda gönderme (Autopilot tarzı)
Greenhouse'un Job Board API'sinde başvuru gönderme ucu şirketin kendi API anahtarını istiyor. Lever'ın API'si de özel soruları göstermiyor. Yani üçüncü taraflar başvuruyu API'yle gönderemiyor, formu tarayıcıda doldurmak zorunda. Simplify bunu yalnızca desteklediği ATS'lerde, kullanıcının "gönder" yetkisiyle yapıyor. Kullanıcının Gönder'e kendisi basması bizim kesin kuralımız olduğu için bu model şimdilik kapsam dışında.

### Doldurma motoru nasıl olmalı
Simplify ve job_app_filler'ın yaklaşımına göre:
- Bilinen ATS'ler için **adaptörler**: Greenhouse, Lever, Ashby, Workable, SmartRecruiters, Workday, Kariyer.net, Youthall ve LinkedIn Easy Apply. Easy Apply yalnızca kullanıcı başlatırsa tek tek doldurulur, hiç gönderilmez ve kazıma yapılmaz.
- Bilinmeyen formlar için **genel eşleme**. Alan etiketi, `autocomplete`, `name` ve çevredeki metin okunur. Eşleşmeyen sorular yapay zekaya gider ve cevap yalnızca Hayat Belgesi'nden üretilir. Kaynağı olmayan bir soru boş bırakılır ve işaretlenir, tahminle doldurulmaz.
- React formlarında değer, yerel setter ve `input`/`change` olaylarıyla yazılır. CV ve ön yazı dosyaları `DataTransfer` ile dosya alanına konur (ilk prototipte hedef sitelerde doğrulanacak).
- Kullanıcının elle düzelttiği her cevap "kayıtlı cevaplar"a eklenir, ürün kullanıldıkça iyileşir.
- Gönder düğmesine asla dokunulmaz. Gönder tıklaması yalnızca **gözlenir** ve başvuru kaydı buradan otomatik oluşur.

## 4. İlan bulma

- **ATS herkese açık API'leri.** Greenhouse, Lever, Ashby, SmartRecruiters, Recruitee, Workable, Personio ve Teamtailor anahtarsız JSON ile ilan yayımlıyor. Greenhouse ilanın form sorularını da veriyor (alan adı, tipi, seçenekler), formu açmadan hazırlık yapılabiliyor. Bu kaynak global şirketler ve uzaktan işler için güçlü, Türkiye için zayıf (bölüm 5).
- **Toplayıcı API'ler.** Careerjet bir yayıncı hesabı istiyor ve her isteğe kullanıcının IP'sini ve tarayıcı bilgisini eklemeyi şart koşuyor. SerpApi (Google Jobs) ayda 250 aramaya kadar ücretsiz, sonrası ücretli. Jooble'ın API sayfası bize 403 verdi, doğrulanamadı.
- **İş alarmı e-postaları.** LinkedIn, Indeed, Kariyer.net ve Youthall alarmları kullanıcının adına ve tercihlerine göre geliyor. Siteyi kazımadan kişisel ilan akışı sağlayan en temiz yol bu. Gmail'de otomatik yönlendirme bir filtreyle yalnızca alarm maillerine uygulanabiliyor. Yönlendirme adresine bir doğrulama bağlantısı gidiyor, bu adres bizim gelen kutumuz olduğunda adım otomatikleşebilir.
- **Platform kuralları.** LinkedIn 8.2 kazımayı yasaklıyor. Kariyer.net'in robots.txt dosyası başvuru tamamlama, başvuru onayı, özgeçmiş, gelen kutusu ve iş alarmı yollarını yasaklıyor ve "copilot" parametreli adresleri de engelliyor. Oturum açarak tarama bu sitelerde ürün özelliği olamaz.
- **"İlanı kaydet."** Eklenti ya da paylaş menüsüyle kullanıcının gördüğü her ilan tek dokunuşla akışa girer (Huntr ve Teal yaklaşımı).

## 5. Türkiye gerçekliği: teknokent firmaları başvuruyu nereden alıyor

Veritabanımızdaki 1491 firmanın web sitesini taradık. Her siteye en fazla iki istek attık: ana sayfa ve bulunan kariyer sayfası. 1269 site yanıt verdi. Tarama betikleri ve ham sonuçlar depo dışında duruyor.

| Bulgu | Firma | Oran |
|---|---|---|
| LinkedIn şirket sayfasına bağlantı | 724 | %57 |
| Tanınan bir ATS'e bağlantı (SuccessFactors, HRpanda, Lever, Workable, BambooHR, Breezy, Workday) | 13 | ~%1 |
| Kariyer.net firma ya da ilan bağlantısı | 26 | %2 |
| Ana sayfadan açıkça bulunan kariyer sayfası | 234 | %18 |
| Bu kariyer sayfalarında e-posta adresi | 155 / 234 | %66 |
| Bu kariyer sayfalarında CV yükleme alanı olan kendi formu | 48 / 234 | %20.5 |
| Bu kariyer sayfalarında CAPTCHA | 65 / 234 | %28 |
| JobPosting yapılandırılmış verisi | 1 | ~%0 |

Sınırlar: Yalnızca ana sayfadaki bağlantılara bakıldı. JavaScript ile oluşan sayfalar ve ana sayfada bağlantısı olmayan kariyer sayfaları kaçmış olabilir. Sayılar alt sınır olarak okunmalı.

**Çıkarım.** Türk teknokent firmalarında ATS neredeyse yok. Başvuru e-postayla, LinkedIn üzerinden ya da firmanın kendi basit formuyla yapılıyor. Simplify tarzı ATS adaptörleri bu kesime ulaşmaz. Bu kesimde işe yarayan üç şey var: e-postayla başvuru (uyarlanmış CV ve ön yazıyla, kullanıcının kendi adresinden, onaylı ve sınırlı), genel form doldurma ve LinkedIn. İlk kullanıcının başvuru geçmişi de bununla uyumlu: 1234 kaydın 941'i teknokent firmalarına, 274'ü e-posta kanalından, yalnızca 5'i LinkedIn kanalından.

## 6. E-posta

- **Gmail kapsamları** (resmi tablo). `gmail.send` "sensitive" sınıfında, OAuth uygulama doğrulaması gerekiyor. `gmail.readonly`, `gmail.metadata`, `gmail.compose` ve `gmail.modify` "restricted" sınıfında. Bu kapsamlarla okunan veri sunucuda saklanır ya da sunucudan geçerse, Google'ın kullanıcı verisi politikası Google'ın belirlediği bir kurumdan yıllık güvenlik değerlendirmesi ve değerlendirme mektubu istiyor. Gelen kutusunu okumak, küçük bir ürün için pahalı ve yavaş bir yol.
- **Uygulama şifresi ve IMAP**, bugün kullandığımız yol. Tek kullanıcı için çalışıyor ama ürün için kötü bir deneyim ve güvenlik açısından zayıf. Uygulama şifresi bütün posta kutusuna erişim veriyor.
- **Önerilen yol:**
  - **Okuma:** Her kullanıcıya bir gelen adresi verilir. Kullanıcı Gmail'de bir filtreyle yalnızca iş alarmlarını bu adrese yönlendirir. Gelen maili bir e-posta işçisi (ör. Cloudflare Email Workers'ın `email()` işleyicisi) alır ve ayrıştırır.
  - **Gönderme:** Mail kullanıcının kendi adresinden gider: Gmail için `gmail.send`, Outlook için Microsoft Graph. Onay kuyruğu ve günlük sınır korunur.
  - **Yanıt takibi:** İlk sürümde kullanıcı yanıtı kendisi işaretler ya da yanıtları aynı adrese yönlendirir. Gmail okuma ancak güvenlik değerlendirmesi göze alınırsa eklenir.

## 7. Ürünleştirme

- **Ödeme.** Google Play'den dağıtılan bir uygulamada uygulama içi dijital özellik ve abonelik ödemeleri Google Play Billing ile alınmak zorunda. Stripe'ın desteklediği ülkeler arasında Türkiye yok. Web tarafında Türk şirketi için iyzico gibi yerel bir sağlayıcı gerekir.
- **Yapay zeka maliyeti.** Rakipler bunu krediye bağlıyor (Simplify haftada 100, Youthall ayda 20-100). Bizde her kullanıcının kendi hesabını bağlaması (BYOK) zaten var. Ürün için "kendi hesabını bağla" ile "bizim sağladığımız sınırlı kredi" birlikte sunulabilir.
- **KVKK.** CV ve başvuru verisi kişisel veri. Aydınlatma metni, açık rıza, silme ve dışa aktarma hakları gerekiyor. Sunucunun ya da yapay zeka sağlayıcısının yurt dışında olması "yurt dışına aktarım" sayılıyor. 2024'teki değişiklikten sonra bu aktarım standart sözleşme gibi güvencelere bağlandı. kvkk.gov.tr bu araştırma sırasında erişilemedi. Bu bölüm canlıya çıkmadan önce birincil kaynaktan ve bir hukukçuyla doğrulanmalı.
- **Çok kullanıcılı veri.** Bugünkü SQLite ve tek şifreli yapı ürün için yetmez. Kullanıcı hesabı, her tabloda kullanıcı kimliği, kullanıcı başına şifrelenmiş sırlar ve dosya deposu gerekiyor.

## 8. Sonuç: neyi tutuyoruz, neyi bırakıyoruz

**Tutulacaklar** (rakiplerde olmayan ya da zayıf olan kısımlar):
- Hayat Belgesi'ne dayalı uyarlama ve uydurma denetimi.
- Yapay zeka dili denetimi.
- Teknokent firma veritabanı.
- Onaylı e-posta başvurusu akışı.
- Görev bazlı model seçimi.
- MCP bağlayıcısı.

**Bırakılacaklar:**
- Başvuru için sunucu tarayıcısı ve canlı ekran akışı.
- Oturum açarak LinkedIn, Indeed ve Kariyer.net kazıma.
- LinkedIn davetlerinin tarayıcıyla otomatik gönderilmesi. Bunun yerine davet notu hazırlanır, kullanıcı profili açıp gönderir.
- Uygulama şifresiyle IMAP.

**Kurulacaklar:**
- Ortak bir doldurma motoru: tarayıcı eklentisi, iPhone Safari uzantısı ve Android uygulama içi tarayıcı aynı motoru kullanır.
- Paylaş menüsü ve "ilanı kaydet".
- Kullanıcı başına gelen e-posta adresi.
- Paylaşılan ilan dizini ve kişiye göre eşleştirme.
- Çok kullanıcılı altyapı.

## Kaynaklar

- Simplify yardım merkezi: Autopilot'a başlangıç (help.simplify.jobs/articles/1784339), Autopilot ile başvuru (1787280), krediler ve başarısız başvurular (4455305), e-posta entegrasyonu (0236686), AI Email (7827896), iPhone Safari Copilot (8759839), desteklenen ülkeler (6895855), MCP (8107058).
- Simplify blog: "Best AI Auto Apply Tools in 2026" (simplify.jobs/blog/best-ai-auto-apply-tools-2026), "Why we built Autopilot" (simplify.jobs/blog/why-we-built-autopilot).
- Simplify Copilot sayfası: simplify.jobs/copilot. Doğruluk oranları: resumly.ai/answers/simplify-jobs-review (jobhire.ai Haziran 2026 testine atıfla), scoutify.com/blog/simplify-review.
- Karşılaştırmalar: dev.to/landedjobs (2026 karşılaştırması), careery.pro, wobo.ai, jobsaicopilot.com (her biri bir rakibin yayını).
- İşe alımcı tarafı: fastcompany.com/91651591 (Greenhouse anketi, 3 Ara 2026), oaki.io/blog/is-auto-apply-safe (LinkedIn UA 8.2 ve NACE 2026), clever.cv (LinkedIn başvuru hacmi), cvjet.co/blog/ai-auto-apply-tools (Ashby), herohunt.ai (Greenhouse "AI doom loop").
- LinkedIn Kullanıcı Sözleşmesi: linkedin.com/legal/user-agreement (8.2).
- Kariyer.net robots.txt: kariyer.net/robots.txt.
- Greenhouse Job Board API: developers.greenhouse.io/job-board.html. Lever Postings API: github.com/lever/postings-api. ATS uç noktaları listesi: github.com/danielhagever/job-board-apis, cavuno.com/blog/ats-platforms-public-job-posting-apis.
- Android: developer.android.com/identity/autofill/autofill-services, android-developers.googleblog.com/2025/02/chrome-3p-autofill-services-update.html, developer.android.com/reference/androidx/webkit/WebViewCompat (addDocumentStartJavaScript).
- react-native-webview Reference.md (injectedJavaScriptForMainFrameOnly).
- Google OAuth politikaları: developers.google.com/identity/protocols/oauth2/policies.
- Gmail kapsamları: developers.google.com/workspace/gmail/api/auth/scopes. Kullanıcı verisi politikası: developers.google.com/terms/api-services-user-data-policy. Gmail yönlendirme: support.google.com/mail/answer/10957.
- Cloudflare Email Workers: developers.cloudflare.com/email-routing/email-workers.
- Google Play ödeme politikası: support.google.com/googleplay/android-developer/answer/9858738. Stripe ülkeleri: stripe.com/global.
- expo-apple-targets: github.com/EvanBacon/expo-apple-targets. WXT: wxt.dev. Firefox Android eklentileri: extensionworkshop.com.
- Açık kaynak: AIHawk (github.com/feder-cr/Jobs_Applier_AI_Agent), JobSpy (github.com/speedyapply/JobSpy), job_app_filler (github.com/berellevy/job_app_filler), Skyvern (github.com/Skyvern-AI/skyvern).
- Diğer: loopcv.pro, huntr.co, tealhq.com, youthall.com, careerjet.com/partners/api, serpapi.com/pricing.
