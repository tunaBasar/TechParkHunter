// favicon.svg'den PNG simgeleri üretir (Playwright + sistem Chrome). Kullanım: node scripts/make-icons.mjs
import { chromium } from 'playwright';
import { readFileSync } from 'node:fs';

const svg = readFileSync('public/favicon.svg', 'utf8');
const inner = svg.replace(/<rect[^>]*\/>/, '');
const out = [['icon-192', 192, false], ['icon-512', 512, false], ['apple-touch-icon', 180, true], ['maskable-512', 512, true]];
const b = await chromium.launch({ channel: 'chrome' });
for (const [name, size, full] of out) {
  const p = await b.newPage({ viewport: { width: size, height: size } });
  const body = full
    ? `<div style="width:${size}px;height:${size}px;background:#0f766e;display:grid;place-items:center"><svg viewBox="0 0 512 512" width="${size * 0.72}" height="${size * 0.72}">${inner}</svg></div>`
    : `<img src="data:image/svg+xml;utf8,${encodeURIComponent(svg)}" width="${size}" height="${size}">`;
  await p.setContent(`<body style="margin:0;background:transparent">${body}</body>`);
  await p.screenshot({ path: `public/icons/${name}.png`, omitBackground: true });
  await p.close();
}
await b.close();
