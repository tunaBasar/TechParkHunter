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

test('Başvur başvuru adresini yeni sekmede açar, eklenti notu ve paket indirme yanında', () => {
  const src = read('src/screens/JobDetail.tsx');
  expect(src).toMatch(/if \(link\) openTab\(link\)/);
  expect(src).toContain("'_blank'");
  expect(src).toContain('Eklenti formu doldurur, gönder düğmesine sen basarsın.');
  expect(src).toContain('EXTENSION_PAGE');
  expect(src).toMatch(/downloadCv|downloadText/);
  expect(read('src/features/desktop/install.ts')).toContain("'/indir/eklenti.html'");
});

test('sürüm 2.0.0, Android yapılandırması yok', () => {
  const cfg = read('app.config.ts');
  expect(cfg).toContain("version: '2.0.0'");
  expect(cfg).not.toMatch(/android:|googleServicesFile|versionCode/);
  const pkg = JSON.parse(read('package.json'));
  for (const dep of ['react-native-webview', 'expo-notifications', '@preeternal/react-native-cookie-manager', 'expo-share-intent']) {
    expect(pkg.dependencies[dep]).toBeUndefined();
  }
});
