# TechParkHunter tarayıcı eklentisi (`extension/`)

Chrome ve Edge için MV3 eklentisi. Yan panelde ilanlar, açık sekmenin başvuru formunu doldurma ve Easy Apply onayı.
Gönder'e her zaman kullanıcı basar. Tek istisna kullanıcının yan panelde onayladığı LinkedIn Easy Apply.

## Kurulum

1. Zip dosyasını aç: `extension/.output/techparkhunter-extension-1.4.0-chrome.zip` (sunucuda `/indir/` altında).
2. Chrome'da `chrome://extensions`, Edge'de `edge://extensions` sayfasını aç.
3. Geliştirici modu'nu aç.
4. Paketlenmemiş yükle'ye bas ve zip'ten çıkan klasörü seç.
5. Araç çubuğundaki TechParkHunter simgesine bas. Yan panel açılır. Sunucu adresi, e-posta ve şifreyle giriş yap.

Güncellemede klasörü yenisiyle değiştir ve eklentiler sayfasında yenile'ye bas.

## Kullanım

- **Akış**: en uygun ilanlar, puana göre. İlana basınca detay ve "Aç ve doldur".
- **Bu sekme**: açık sekmede "Doldur". Dolan ve eksik alan sayısı, eksikler listesi, kopyalanacak cevaplar ve ön yazı.
  Sekme bir ilanla eşleşmezse "İlan olarak kaydet". Eksik alanlar sayfada sarı çerçeveyle işaretli kalır.
- **Cevaplar**: kayıtlı cevaplar. Formda kendi yazdığın cevaplar gönderimden sonra buraya eklenir.
- **Easy Apply**: ayarlarda açıksa ve motor son adıma geldiyse yan panelde onay kartı ve tarayıcı bildirimi çıkar.
  Sayfada bir şey değişirse kart geçersiz olur.

## İzinler

| İzin | Neden |
|---|---|
| `sidePanel` | Yan panel. WXT ekler. |
| `storage` | Sunucu adresi ve oturum belirteci `chrome.storage.local`'da, doldurma açık sekmeler `storage.session`'da. |
| `scripting` | "Doldur"a basınca motoru sekmenin bütün çerçevelerine koymak. |
| `webNavigation` | Doldurma açık sekmede sonradan yüklenen çerçeveleri ve sayfa geçişlerini görmek, motoru yeni çerçeveye koymak. |
| `notifications` | Easy Apply onayı beklerken ve başvuru kaydedilince bildirim. |
| Sunucu adresi | `https://82-70-229-159.sslip.io/*`. Başka sunucuya girişte yalnız o adres için izin istenir. |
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
| `src/lib/host.ts` | Sekme oturumu: fill yükü, sorular, gönderim kaydı, Easy Apply. Android `BrowserScreen` ile aynı akış. |
| `src/lib/route.ts`, `src/lib/easyApply.ts` | Android `bridge.ts` ve `easyApply.ts` ile aynı saf mantık. |
| `src/ui/` | Yan panel, React. Renk, aralık ve yazı ölçüsü `mobile/src/theme/tokens.ts`'ten. |

## Geliştirme

```
npm install
npm test                 # vitest: yönlendirme, taşıyıcı, onay durum makinesi, protokol
npm run typecheck
npm run build            # .output/chrome-mv3
npm run zip              # .output/techparkhunter-extension-1.4.0-chrome.zip
npm run build:firefox    # .output/firefox-mv3, denenmedi
TPH_E2E=1 npx wxt build && cd ../backend && uv run python ../extension/scripts/e2e.py --greenhouse <herkese açık ilan>
```

Uçtan uca test yerel backend'i scratch veriyle başlatır, eklentiyi gerçek Chromium'a paketlenmemiş yükler. Test derlemesi
`.output-e2e`'ye yazılır ve izin penceresi otomasyonda açılamadığı için `<all_urls>` baştan verilir. Dağıtılan derleme bu değildir.

## Firefox

WXT yan paneli Firefox'ta `sidebar_action`'a çevirir. `npm run build:firefox` derleniyor ama Firefox'ta denenmedi.
Desteklenen tarayıcılar Chrome ve Edge.
