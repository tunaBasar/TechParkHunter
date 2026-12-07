// Mock modda ekran görüntüleri: VITE_USE_MOCKS=1 npx vite --port 5199 çalışırken `node scripts/shots.mjs`
import { chromium } from 'playwright';
import { mkdirSync } from 'node:fs';

const OUT = '/home/basar/.jcode/scratch/ui-shots';
mkdirSync(OUT, { recursive: true });
const BASE = 'http://localhost:5199';
const sizes = [['390x844', 390, 844], ['768x1024', 768, 1024], ['1280x800', 1280, 800]];
const routes = [
  ['02-akis', '/'], ['03-ilan-detay', '/ilan/j1'], ['03b-ilan-sinyal', '/ilan/j5'], ['04-basvurularim', '/basvurularim'], ['05-onay-kuyrugu', '/onay'],
  ['05b-canli-gorunum', '/canli/ornek'], ['06-ben', '/ben'], ['07-arama-profili', '/profil'], ['08-saglayicilar', '/saglayicilar'],
  ['09-kaynaklar', '/kaynaklar'], ['10-ayarlar', '/ayarlar'], ['11-firmalar', '/firmalar'], ['12-menu', '/menu'],
];
const b = await chromium.launch({ channel: 'chrome' });
for (const [tag, w, h] of sizes) {
  const ctx = await b.newContext({ viewport: { width: w, height: h }, deviceScaleFactor: 1, locale: 'tr-TR' });
  const p = await ctx.newPage();
  const errs = [];
  p.on('console', (m) => m.type() === 'error' && errs.push(m.text()));
  p.on('pageerror', (e) => errs.push(String(e)));
  await p.goto(BASE + '/giris'); await p.waitForTimeout(500);
  await p.screenshot({ path: `${OUT}/01-giris-${tag}.png` });
  await p.fill('#pw', 'deneme-sifre-123'); await p.click('button.btn-primary'); await p.waitForURL(BASE + '/');
  // sihirbaz
  await p.goto(BASE + '/kurulum'); await p.waitForTimeout(400);
  await p.screenshot({ path: `${OUT}/01b-kurulum-1-saglayici-${tag}.png` });
  await p.click('text=Claude (Anthropic)'); await p.fill('#secret', 'sk-ant-sahte'); await p.click('text=Sağlayıcıyı ekle'); await p.waitForTimeout(600);
  await p.waitForSelector('button.btn-primary:not([disabled]):has-text("Devam")'); await p.click('button.btn-primary:has-text("Devam")'); await p.waitForTimeout(300);
  await p.screenshot({ path: `${OUT}/01c-kurulum-2-belge-${tag}.png` });
  await p.click('text=Şimdilik atla'); await p.waitForTimeout(300);
  await p.screenshot({ path: `${OUT}/01d-kurulum-3-profil-${tag}.png` });
  await p.click('text=Şimdilik atla'); await p.waitForTimeout(500);
  await p.screenshot({ path: `${OUT}/01e-kurulum-4-kaynaklar-${tag}.png` });
  for (const [name, path] of routes) {
    await p.goto(BASE + path); await p.waitForTimeout(700);
    await p.screenshot({ path: `${OUT}/${name}-${tag}.png`, fullPage: name === '03-ilan-detay' || name === '10-ayarlar' });
  }
  await p.goto(BASE + '/'); await p.waitForTimeout(500); await p.click('text=İlan ekle'); await p.waitForTimeout(300);
  await p.screenshot({ path: `${OUT}/02b-ilan-ekle-${tag}.png` });
  await p.goto(BASE + '/firmalar'); await p.waitForTimeout(500); await p.click('text=Örnek Yazılım A.Ş.'); await p.waitForTimeout(300);
  await p.screenshot({ path: `${OUT}/11b-firma-detay-${tag}.png` });
  // yatay taşma denetimi
  for (const [, path] of routes) {
    await p.goto(BASE + path); await p.waitForTimeout(300);
    const o = await p.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    if (o > 0) console.log('YATAY TASMA', tag, path, o);
  }
  console.log(tag, 'konsol hataları:', errs.length ? errs : 'yok');
  await ctx.close();
}
await b.close();
