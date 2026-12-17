import fs from 'fs';
import path from 'path';

const root = path.join(__dirname, '..', '..');
const read = (p: string) => fs.readFileSync(path.join(root, p), 'utf8');

test('yalnız masaüstü rotaları kalır', () => {
  for (const gone of ['tarayici', 'web-giris', 'site-profilleri', 'onay.tsx', 'toplu.tsx', 'asistan.tsx', 'platformlar.tsx']) {
    expect(fs.existsSync(path.join(root, 'app', gone))).toBe(false);
  }
  expect(read('app/kaynaklar.tsx')).toContain('SourcesScreen');
  expect(read('app/kuyruk.tsx')).toContain('Queue');
  expect(fs.existsSync(path.join(root, 'modules'))).toBe(false);
});

test('Başvur başvuru adresini yeni sekmede açar, not eklenti demez, paket indirme yanında', () => {
  const src = read('src/screens/JobDetail.tsx');
  expect(src).toMatch(/if \(link\) openTab\(link\)/);
  expect(src).toContain("'_blank'");
  expect(src).toContain('Başvuru sayfası açılır. Formu paketteki CV ve bilgilerle sen doldurursun, gönder düğmesine sen basarsın.');
  expect(src).not.toMatch(/eklenti|extension/i);
  expect(src).toMatch(/downloadCv|downloadText/);
  expect(fs.existsSync(path.join(root, 'src/features/desktop/ExtensionRow.tsx'))).toBe(false);
  expect(fs.existsSync(path.join(root, 'app/kayitli-cevaplar.tsx'))).toBe(false);
});

test('sürüm 1.0.1, Android yapılandırması yok', () => {
  const cfg = read('app.config.ts');
  expect(cfg).toContain("version: '1.0.1'");
  expect(cfg).not.toMatch(/android:|googleServicesFile|versionCode/);
  const pkg = JSON.parse(read('package.json'));
  for (const dep of ['react-native-webview', 'expo-notifications', '@preeternal/react-native-cookie-manager', 'expo-share-intent']) {
    expect(pkg.dependencies[dep]).toBeUndefined();
  }
});

test('giriş, kayıt, davet, arkadaş, yönetici, hesap ekranları yok; uygulama doğrudan açılır', () => {
  for (const gone of ['app/giris.tsx', 'app/hesap.tsx', 'app/arkadaslar.tsx', 'src/lib/auth.tsx', 'src/lib/account.ts', 'src/screens/Login.tsx']) {
    expect(fs.existsSync(path.join(root, gone))).toBe(false);
  }
  const layout = read('app/_layout.tsx');
  expect(layout).not.toMatch(/Protected|useAuth|AuthProvider/);
  expect(read('src/lib/storage.ts')).not.toMatch(/tph_token|tph_server/);
});

test('sihirbaz altı adım, yükleme adımı ve web push yok, Claude bağlama yeni uçları kullanır', () => {
  const w = read('src/screens/Wizard.tsx');
  for (const t of ['Sağlayıcı', 'Hayat Belgesi', 'Mevcut CV', 'Başvuran bilgileri', 'Arama planı', "Claude Desktop'a bağla"]) expect(w).toContain(t);
  expect(w).not.toMatch(/Masaüstü uygulaması olarak yükle|DesktopSteps/);
  const api = read('src/api/index.ts');
  expect(api).toContain("'/claude-desktop/connect'");
  expect(api).toContain("'/claude-desktop/status'");
  expect(read('src/features/desktop/ClaudeConnect.tsx')).toContain("Claude Desktop'u yeniden başlat.");
});
