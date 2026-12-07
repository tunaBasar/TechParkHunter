# Teknoloji Geliştirme Bölgeleri (Ankara ve batısı)

Kaynak: Sanayi ve Teknoloji Bakanlığı, resmi TGB listesi (https://teknopark.sanayi.gov.tr/Home/TgbListesi, 115 bölge). Boylamı Ankara'ya eşit ya da daha batıda olan **75 bölge** alındı (Zonguldak, Karabük, Bartın dahil). Son güncelleme: 2026-12-07.

Durumlar: **yapılandırıldı** (bu çalışmada YAML yazıldı, ilk sayfada denendi), **mevcut** (daha önce yazılmış YAML, yeniden denenmedi; yalnızca İzmir Bilimpark yeniden denendi), **liste var, yapılandırılmadı** (herkese açık firma sayfası var ama seçici çıkarılamadı), **herkese açık liste yok** (ana sayfada firma sayfası bulunamadı), **doğrulanamadı** (site erişilemedi, 403 verdi ya da resmi listede web adresi yok). İstanbul bölgeleri `remote_only: true`: yalnızca uzaktan ilanlar için kullanılır.

| Şehir | Bölge | Site | Firma listesi | Durum | YAML |
|---|---|---|---|---|---|
| Afyonkarahisar | Afyon Uşak Zafer | https://www.zaferteknopark.com.tr | https://www.zaferteknopark.com.tr/firmalar/ | yapılandırıldı | `zafer_teknopark.yaml` |
| Ankara | ASBÜ Sosyal İnovasyon ve Girişimcilik | https://www.asbusosyokent.com | https://www.asbusosyokent.com/firma-arsiv | yapılandırıldı | `asbu_sosyokent.yaml` |
| Ankara | ASO Teknopark | - | - | doğrulanamadı (web adresi resmi listede yok, incelenmedi) | - |
| Ankara | Ankara Bilim Üniversitesi | - | - | doğrulanamadı (site erişilemedi (bağlantı reddedildi)) | - |
| Ankara | Ankara Teknoloji Geliştirme Bölgesi | https://www.cyberpark.com.tr | https://www.cyberpark.com.tr/firma-arsiv | mevcut | `bilkent_cyberpark.yaml` |
| Ankara | Ankara Teknopark | https://www.teknoparkankara.com.tr | https://www.teknoparkankara.com.tr/companies/ | mevcut | `teknopark_ankara.yaml` |
| Ankara | Ankara Yıldırım Beyazıt Üniversitesi | - | - | doğrulanamadı (web adresi resmi listede yok, incelenmedi) | - |
| Ankara | Ankara Üniversitesi | https://www.ankarateknokent.com | https://www.ankarateknokent.com/firmalar | yapılandırıldı | `ankara_universitesi_teknokent.yaml` |
| Ankara | Gazi Teknopark | https://www.gaziteknopark.com.tr | https://www.gaziteknopark.com.tr/allcompany | yapılandırıldı | `gazi_teknopark.yaml` |
| Ankara | Hacettepe Üniversitesi | https://www.hacettepeteknokent.com.tr | https://www.hacettepeteknokent.com.tr/tr/firma_rehberi/savunma_sanayi_havacilik-27 | yapılandırıldı | `hacettepe_teknokent.yaml`, `hacettepe_teknokent_yazilim.yaml`, `hacettepe_teknokent_bilgisayar.yaml` |
| Ankara | ODTÜ TEKNOKENT | https://www.odtuteknokent.com.tr | - | doğrulanamadı (firma listesi sayfası yönlendirme hatası verdi; doğrulanamadı) | - |
| Ankara | ODTÜ Uzay Teknolojileri | - | - | doğrulanamadı (web adresi resmi listede yok, incelenmedi) | - |
| Ankara | Ostim Ekopark | https://ostimteknopark.com.tr | https://ostimteknopark.com.tr/tr/firmalar-119 | yapılandırıldı | `ostim_teknopark.yaml` |
| Ankara | TOBB Ekonomi ve Teknoloji Üniversitesi | - | - | doğrulanamadı (site 403 döndü (otomasyona kapalı)) | - |
| Ankara | TeknoHAB Teknoloji Geliştirme Bölgesi | https://www.teknohab.com.tr | - | herkese açık liste yok (ana sayfada firma bağlantısı bulunamadı) | - |
| Antalya | ALANYA TEKNOLOJİ GELİŞTİRME BÖLGESİ | https://alanyatgb.com | https://alanyatgb.com/firmalar/ | liste var, yapılandırılmadı (firma sayfası boş render ediliyor (https://alanyatgb.com/firmalar/); seçici doğrulanamadı) | - |
| Antalya | Antalya Organize Sanayi Bölgesi | https://www.antalyaosbteknopark.com | https://www.antalyaosbteknopark.com/tr/firmalar | mevcut | `antalya_osb_teknopark.yaml` |
| Antalya | Batı Akdeniz Teknokenti | https://www.antalyateknokent.com.tr | https://www.antalyateknokent.com.tr/tr/ar-ge-1-binasi | mevcut | `antalya_teknokent.yaml` |
| Aydın | Adnan Menderes Üniversitesi | https://www.adu.edu.tr | - | herkese açık liste yok (ana sayfada firma bağlantısı bulunamadı) | - |
| Balıkesir | Balıkesir Üniversitesi | https://www.bauntek.com.tr | https://www.bauntek.com.tr/bauntek/firmalar | yapılandırıldı | `balikesir_bauntek.yaml` |
| Balıkesir | Bandırma Onyedi Eylül Üniversitesi | https://www.bandirma.edu.tr | - | herkese açık liste yok (ana sayfada firma bağlantısı bulunamadı) | - |
| Bartın | Bartın Üniversitesi | https://www.bartin.edu.tr | https://www.bartin.edu.tr/haberler/barude-ogrenci-kulupleri-yeni-uyeleriyle-bulustu.html | liste var, yapılandırılmadı | - |
| Bolu | Bolu Teknoloji Geliştirme Bölgesi | - | - | doğrulanamadı (web adresi resmi listede yok, incelenmedi) | - |
| Burdur | Mehmet Akif Ersoy Üniversitesi MAKÜ BAKA | https://www.mehmetakif.edu.tr/tr | - | herkese açık liste yok (ana sayfada firma bağlantısı bulunamadı) | - |
| Bursa | Bursa Teknik Üniversitesi | https://bursateknopark.com | https://bursateknopark.com/firmalar/ | mevcut | `bursa_teknopark.yaml` |
| Bursa | Ulutek Teknoloji Geliştirme Bölgesi | https://ulutekpartnerim.com | https://ulutekpartnerim.com/firmalar | yapılandırıldı | `bursa_ulutek.yaml` |
| Denizli | Denizli OSB | https://www.denizliosbteknopark.com | https://www.denizliosbteknopark.com/firmalar | liste var, yapılandırılmadı (firma sayfası boş render ediliyor (https://www.denizliosbteknopark.com/firmalar); seçici doğrulanamadı) | - |
| Denizli | Pamukkale Üniversitesi | https://www.pauteknokent.com | - | herkese açık liste yok (ana sayfada firma bağlantısı bulunamadı) | - |
| Düzce | Düzce Teknopark | - | - | herkese açık liste yok (alan adı çözümlenemedi) | - |
| Edirne | Trakya Üniversitesi Edirne | https://www.trakyateknopark.com.tr | https://www.trakyateknopark.com.tr/firmalarimiz | yapılandırıldı | `trakya_teknopark.yaml` |
| Eskişehir | Eskişehir | https://atap.com.tr | - | herkese açık liste yok (ana sayfada firma bağlantısı bulunamadı) | - |
| Eskişehir | TEKNOGÜ Teknoloji Geliştirme Bölgesi | https://www.ogu.edu.tr | - | herkese açık liste yok (ana sayfada firma bağlantısı bulunamadı) | - |
| Isparta | Göller Bölgesi | https://gbteknokent.com | https://gbteknokent.com/firmalar/ | mevcut | `gbteknokent_isparta.yaml` |
| Karabük | Karabük Üniversitesi | https://karabukteknokent.com.tr | https://karabukteknokent.com.tr/firmalarimiz/arge-firmalari | yapılandırıldı | `karabuk_teknokent.yaml` |
| Kocaeli | Bilişim Vadisi | https://bilisimvadisi.com.tr | https://bilisimvadisi.com.tr/hakkimizda/firmalar/ | herkese açık liste yok (firma sayfasında metin listesi yok (https://bilisimvadisi.com.tr/hakkimizda/firmalar/)) | - |
| Kocaeli | GOSB Teknopark | https://gosbteknopark.com | https://gosbteknopark.com/firmalar | mevcut | `gosb_teknopark.yaml` |
| Kocaeli | Gebze Teknik Üniversitesi | https://www.gtu.edu.tr | - | herkese açık liste yok (ana sayfada firma bağlantısı bulunamadı) | - |
| Kocaeli | Kocaeli Üniversitesi | https://kouteknopark.com | https://kouteknopark.com/firmalarimiz/ | mevcut | `kou_teknopark.yaml` |
| Kocaeli | Tübitak-Marmara Araştırma Merkezi Teknopark | https://marmarateknokent.com.tr | https://marmarateknokent.com.tr/firmalar/ | yapılandırıldı | `marmara_teknokent_tubitak.yaml` |
| Konya | Konya Teknoloji Geliştirme Bölgesi | https://innopark.com.tr | https://innopark.com.tr/firmalarimiz | yapılandırıldı | `konya_innopark.yaml` |
| Konya | Selçuk Üniversitesi | https://www.konyateknokent.com.tr | - | herkese açık liste yok (ana sayfada firma bağlantısı bulunamadı) | - |
| Kütahya | Kütahya Dumlupınar Tasarım | https://dumlupinarteknokent.com/tr | https://argeportal.dumlupinarteknokent.com/onbasvuruformu | liste var, yapılandırılmadı | - |
| Kırklareli | Kırklareli Üniversitesi | https://www.klu.edu.tr | https://kugam.klu.edu.tr/ | liste var, yapılandırılmadı | - |
| Manisa | Celal Bayar Üniversitesi | - | - | doğrulanamadı (site 403 döndü (otomasyona kapalı)) | - |
| Muğla | Muğla Sıtkı Koçman Üniversitesi | https://www.muglateknopark.com.tr | https://www.muglateknopark.com.tr/firmalar | yapılandırıldı | `mugla_teknopark.yaml` |
| Sakarya | Sakarya Uygulamalı Bilimler Üniversitesi | https://nehirteknokent.com | https://nehirteknokent.com/bilgi/firma-basvurusu | liste var, yapılandırılmadı (firma sayfası boş render ediliyor (https://nehirteknokent.com/bilgi/firmalar); seçici doğrulanamadı) | - |
| Sakarya | Sakarya Üniversitesi | https://www.sakaryateknokent.com | https://www.sakaryateknokent.com/firmalar | liste var, yapılandırılmadı (liste var (https://www.sakaryateknokent.com/firmalar), istemci tarafı render; seçici doğrulanamadı) | - |
| Tekirdağ | Namık Kemal Üniversitesi | https://www.nku.edu.tr | https://bhi.nku.edu.tr/haberler/isletme-ve-girisimcilik-toplulugu-merinos-hali-sanayi-ve-ticaret-as-teknik-gezi/s/72496 | liste var, yapılandırılmadı | - |
| Yalova | Yalova Teknoloji Geliştirme Bölgesi | - | - | doğrulanamadı (web adresi resmi listede yok, incelenmedi) | - |
| Zonguldak | Zonguldak | https://www.beun.edu.tr | - | herkese açık liste yok (ana sayfada firma bağlantısı bulunamadı) | - |
| Çanakkale | Çanakkale | https://www.canakkaleteknopark.com.tr | https://www.canakkaleteknopark.com.tr/firmalar | mevcut | `canakkale_teknopark.yaml` |
| İstanbul (uzaktan) | Altınbaş Üniversitesi | https://www.altinbas.edu.tr | - | herkese açık liste yok (ana sayfada firma bağlantısı bulunamadı) | - |
| İstanbul (uzaktan) | Biruni Üniversitesi | https://biruniteknopark.com | - | herkese açık liste yok (ana sayfada firma bağlantısı bulunamadı) | - |
| İstanbul (uzaktan) | Boğaziçi Üniversitesi Kandilli | https://bogazici.edu.tr | https://ogretimuyeleri.bogazici.edu.tr/ | liste var, yapılandırılmadı | - |
| İstanbul (uzaktan) | Boğaziçi Üniversitesi | https://bogazici.edu.tr | https://ogretimuyeleri.bogazici.edu.tr/ | liste var, yapılandırılmadı | - |
| İstanbul (uzaktan) | Dudullu OSB Boğaziçi Üniversitesi | https://budotek.com.tr | https://budotek.com.tr/girisimci-firmalarimiz/ | yapılandırıldı | `budotek_istanbul.yaml` |
| İstanbul (uzaktan) | Esenler Akıllı Şehir Odaklı İhtisas | https://www.teknoparkesenler.com.tr | https://www.teknoparkesenler.com.tr/teknopark-esenler-girisimci-kabulune-basladi | liste var, yapılandırılmadı | - |
| İstanbul (uzaktan) | Kadir Has Üniversitesi Silivri | https://khasteknopark.com.tr | https://khasteknopark.com.tr/firmalar/ | yapılandırıldı | `kadir_has_teknopark.yaml` |
| İstanbul (uzaktan) | Marmara Üniversitesi | https://www.marmaratek.com.tr | https://www.marmaratek.com.tr/firmalar | yapılandırıldı | `marmara_universitesi_teknopark.yaml` |
| İstanbul (uzaktan) | Milli Savunma Üniversitesi | - | - | doğrulanamadı (web adresi resmi listede yok, incelenmedi) | - |
| İstanbul (uzaktan) | POLSAN Teknoloji Geliştirme Bölgesi | https://www.polsanteknokent.com.tr | - | herkese açık liste yok (ana sayfada firma bağlantısı bulunamadı) | - |
| İstanbul (uzaktan) | Sağlık Bilimleri Üniversitesi Sağlık Teknokenti | https://teknopolistanbul.com | https://teknopolistanbul.com/firmalarimiz/ | yapılandırıldı | `sbu_teknopol_istanbul.yaml` |
| İstanbul (uzaktan) | Yıldız Teknik Üniversitesi | https://www.yildizteknopark.com.tr | https://www.yildizteknopark.com.tr/firmalarimiz | yapılandırıldı | `yildiz_teknopark.yaml` |
| İstanbul (uzaktan) | İTÜ Teknopark | https://1773ituteknopark.com | https://1773ituteknopark.com/firmalarimiz/ | yapılandırıldı | `itu_teknopark_1773.yaml` |
| İstanbul (uzaktan) | İstanbul Finans ve Teknoloji Üssü | https://fintech.zone | - | herkese açık liste yok (ana sayfada firma bağlantısı bulunamadı) | - |
| İstanbul (uzaktan) | İstanbul Medeniyet Üniversitesi | https://www.medeniyet.edu.tr/tr | https://www.medeniyet.edu.tr/tr/universitemiz/yonetim/senato-uyeleri | liste var, yapılandırılmadı | - |
| İstanbul (uzaktan) | İstanbul Sabahattin Zaim Üniversitesi | https://www.zaimteknopark.com | - | herkese açık liste yok (ana sayfada firma bağlantısı bulunamadı) | - |
| İstanbul (uzaktan) | İstanbul Teknik Üniversitesi Arı Teknokent | https://firmalar.ariteknokent.com.tr | https://firmalar.ariteknokent.com.tr | mevcut | `itu_ari.yaml` |
| İstanbul (uzaktan) | İstanbul Teknoloji Geliştirme Bölgesi | https://teknoparkistanbul.com.tr | https://teknoparkistanbul.com.tr/firmalar | mevcut | `teknopark_istanbul.yaml` |
| İstanbul (uzaktan) | İstanbul Üniversitesi ve İstanbul Üniversitesi-Cerrahpaşa | https://www.entertech.com.tr | - | herkese açık liste yok (ana sayfada firma bağlantısı bulunamadı) | - |
| İzmir | Dokuz Eylül | https://www.depark.com | https://www.depark.com/firmalar/ | mevcut | `depark.yaml` |
| İzmir | Ege Teknopark | https://www.egeteknopark.com.tr/tr | - | herkese açık liste yok (ana sayfada firma bağlantısı bulunamadı) | - |
| İzmir | Kuzey İzmir | https://www.teknoparkizmir.com.tr | https://www.teknoparkizmir.com.tr/tr/firmalar | yapılandırıldı | `teknopark_izmir.yaml` |
| İzmir | İzmir Bilim ve Teknoloji Parkı | https://izmirbilimpark.com.tr | https://izmirbilimpark.com.tr/aktif-firmalar/ | mevcut | `izmir_bilimpark.yaml` |
| İzmir | İzmir Teknoloji Geliştirme Bölgesi | https://www.teknoparkizmir.com.tr | https://www.teknoparkizmir.com.tr/tr/firmalar | yapılandırıldı | `teknopark_izmir.yaml` |

## Özet

- yapılandırıldı: 21
- herkese açık liste yok: 19
- mevcut: 13
- liste var, yapılandırılmadı: 12
- doğrulanamadı: 10

## Notlar

- Hacettepe Teknokent: `div.firma` kartı, detayda `div.firma_detay_bilgi` (telefon, web, e-posta). Savunma ve havacılık kategorisi `hacettepe_teknokent`, yazılım ve bilgisayar kategorileri ayrı YAML (`_yazilim`, `_bilgisayar`).
- Gazi Teknopark: kartlarda ad yok (yalnızca logo); sayfanın kullandığı herkese açık JSON uç noktasından tek GET ile okunur (`api:` bölümü).
- OSTİM Ekopark: tek sayfada ~180 firma, detay sayfası ad dışında bilgi içermiyor.
- Ön eleme kaldırıldı: `is_relevant_company` artık motorda çağrılmıyor; uygunluk kararı yapay zeka değerlendirmesinde.
- Çeşitli yapılandırılmış sitelerde yalnızca ilk sayfa doğrulandı; sayfalamalı olanlar (`bursa_ulutek`) sonraki sayfalar için `a[rel='next']` kullanır ve ilk çalıştırmada izlenmeli.
- Yapılandırma eklemek: `backend/app/scraping/sites/<slug>.yaml`, `site.city` zorunlu, İstanbul için `remote_only: true`.

