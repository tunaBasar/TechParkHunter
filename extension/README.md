# TechParkHunter tarayıcı eklentisi (`extension/`)

Chrome ve Edge için MV3 eklentisi. Yan panelde ilanlar, açık sekmenin başvuru formunu doldurma, ilanı kaydetme/eşleştirme ve paket CV dosyasını ekleme.
Gönder'e her zaman kullanıcı basar, istisna yok.

## Kurulum

1. Zip dosyasını aç: `extension/.output/techparkhunter-extension-1.5.1-chrome.zip` (yerel uygulamada `/indir/` altında).
2. Chrome'da `chrome://extensions`, Edge'de `edge://extensions` sayfasını aç.
3. Geliştirici modu'nu aç.
4. Paketlenmemiş yükle'ye bas ve zip'ten çıkan klasörü seç.
5. Araç çubuğundaki TechParkHunter simgesine bas. Yan panel açılır. Giriş gerekmez. Yerel uygulama açık olmalı. Varsayılan adres `http://127.0.0.1:8765`. Uygulama farklı port gösteriyorsa "Yerel uygulama adresi" alanına o adresi yaz ve "Bağlantıyı kaydet"e bas.

Güncellemede klasörü yenisiyle değiştir ve eklentiler sayfasında yenile'ye bas.

## Kullanım

- **Akış**: en uygun ilanlar, puana göre. İlana basınca detay ve "Aç ve doldur".
- **Bu sekme**: açık sekmede "Doldur". Dolan ve eksik alan sayısı, eksikler listesi, kopyalanacak cevaplar ve ön yazı.
  Sekme bir ilanla eşleşmezse "İlan olarak kaydet". Eksik alanlar sayfada sarı çerçeveyle işaretli kalır.
- **Cevaplar**: kayıtlı cevaplar. Formda kendi yazdığın cevaplar gönderimden sonra buraya eklenir.
  Sayfada bir şey değişirse kart geçersiz olur.

## İzinler

| İzin | Neden |
|---|---|
| `sidePanel` | Yan panel. WXT ekler. |
| `storage` | Yalnız yerel uygulama adresi `chrome.storage.local`'da, doldurma açık sekmeler `storage.session`'da. |
| `scripting` | "Doldur"a basınca motoru sekmenin bütün çerçevelerine koymak. |
| `webNavigation` | Doldurma açık sekmede sonradan yüklenen çerçeveleri ve sayfa geçişlerini görmek, motoru yeni çerçeveye koymak. |
| `notifications` | Başvuru kaydedilince bildirim. |
| Sunucu adresi | `http://127.0.0.1/*`. Port değişebilir. Uzak sunucu, localhost takma adı ve HTTPS adresleri kabul edilmez. |
| Bilinen başvuru siteleri | Greenhouse, Lever, Ashby, Workable, SmartRecruiters, Workday, linkedin.com/jobs, kariyer.net, youthall.com. Motor bu sitelerde kendiliğinden kurulur ama kullanıcı basmadan doldurmaz. |
| `<all_urls>` isteğe bağlı | İlk "Doldur" ya da "Aç ve doldur"da istenir. Başvuru formları şirket sitelerinde ve farklı kökenli iframe'lerde olabilir. Verilmezse yalnız bilinen siteler çalışır. |

`tabs`, `activeTab`, `cookies`, `history` istenmez. Motor sayfa içeriğini dışarı göndermez. Sunucuya yalnız form etiketleri,
sorular ve kullanıcının düzelttiği cevaplar gider.

## Mimari

| Dosya | Görev |
|---|---|
| `../engine/src/transports/port.ts` | `chrome.runtime.connect` tabanlı `Transport`. Bağlantı koparsa yeniden bağlanır, son `hello`yu tekrarlar. |
| `../engine/src/transports/extension-entry.ts` | Eklenti paketi girişi: önce taşıyıcı, sonra motor. |
| `scripts/build-engine.mjs` | Motoru tek IIFE olarak `public/engine.js`'e derler. |
| `entrypoints/background.ts` | Çerçeve başına bağlantılar, enjeksiyon, webNavigation, bildirimler. |
| `src/lib/router.ts` | Bağlantıları `tabId` ve `sender.frameId` ile tutar, yan panele yönlendirir. |
| `src/lib/host.ts` | Sekme oturumu: fill yükü, sorular, gönderim kaydı. |
| `src/lib/route.ts` | Çerçeve yönlendirmesi (saf mantık). |
| `src/ui/` | Yan panel, React. Renk, aralık ve yazı ölçüsü `src/ui/tokens.ts`'ten. |

## Geliştirme

```
npm install
npm test                 # vitest: yönlendirme, taşıyıcı, onay durum makinesi, protokol
npm run typecheck
npm run build            # .output/chrome-mv3
npm run zip              # .output/techparkhunter-extension-1.5.1-chrome.zip
npm run build:firefox    # .output/firefox-mv3, denenmedi
TPH_E2E=1 npx wxt build && cd ../backend && uv run python ../extension/scripts/e2e.py --greenhouse <herkese açık ilan>
```

Uçtan uca test yerel backend'i scratch veriyle başlatır, eklentiyi gerçek Chromium'a paketlenmemiş yükler. Test derlemesi
`.output-e2e`'ye yazılır ve izin penceresi otomasyonda açılamadığı için `<all_urls>` baştan verilir. Dağıtılan derleme bu değildir.

## Firefox

WXT yan paneli Firefox'ta `sidebar_action`'a çevirir. `npm run build:firefox` derleniyor ama Firefox'ta denenmedi.
Desteklenen tarayıcılar Chrome ve Edge.

## Kurulu işareti

Eklenti, ayarlardaki sunucu adresinin kökenindeki sayfalarda `<html data-tph-extension="<sürüm>">` özniteliğini koyar; web uygulaması kurulu olduğunu buradan anlar. Yeni izin yok: yalnız loopback köken izni kullanılır, izin yoksa işaret konmaz. Sayfadan veri okunmaz, form doldurulmaz. Sunucu ayarlı değilse hiçbir şey yapılmaz.

Eski sürümden kalan uzak sunucu adresi kullanılmaz, varsayılan yerel adrese dönülür. Eski giriş bilgileri ilk okumada kaldırılır. API ve CV istekleri yalnız kayıtlı loopback kökenine gider, yönlendirmeler izlenmez.
