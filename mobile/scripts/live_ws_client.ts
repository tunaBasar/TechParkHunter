/**
 * live_check.py'nin çağırdığı WebSocket istemcisi. Mobil uygulamanın KENDİ eşleme ve
 * kodlama kodunu (src/features/live/geometry.ts, protocol.ts) kullanır.
 * Ortam: API, TOKEN, SID, SHOTS.
 */
import { writeFileSync } from 'node:fs';
import { fitRect, mapTap, type Size, type Zoom } from '../src/features/live/geometry';
import { decodeText, encode, jpegSize, type ClientMsg } from '../src/features/live/protocol';

const API = process.env.API!;
const TOKEN = process.env.TOKEN!;
const SID = process.env.SID!;
const SHOTS = process.env.SHOTS ?? '.';
const wsUrl = (tok: string) => `${API.replace(/^http/, 'ws')}/api/live/${SID}?token=${encodeURIComponent(tok)}`;
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
const fails: string[] = [];
const check = (ok: boolean, msg: string) => {
  console.log(`${ok ? 'OK  ' : 'HATA'} ${msg}`);
  if (!ok) fails.push(msg);
};

async function getJson(path: string) {
  const r = await fetch(`${API}${path}`, { headers: { Authorization: `Bearer ${TOKEN}` } });
  return r.json();
}

async function badToken() {
  const code = await new Promise<number>((res) => {
    const ws = new WebSocket(wsUrl('kotu-token'));
    ws.onclose = (e) => res(e.code);
    ws.onerror = () => {};
  });
  check(code === 4401, `kötü token kapanış kodu ${code} (4401 bekleniyor)`);
}

async function main() {
  await badToken();

  const ws = new WebSocket(wsUrl(TOKEN));
  ws.binaryType = 'arraybuffer';
  const frames: { t: number; size: number; buf: ArrayBuffer }[] = [];
  const states: string[] = [];
  ws.onmessage = (ev) => {
    if (typeof ev.data === 'string') {
      const m = decodeText(ev.data);
      if (m) states.push(m.state);
    } else frames.push({ t: Date.now(), size: (ev.data as ArrayBuffer).byteLength, buf: ev.data as ArrayBuffer });
  };
  await new Promise<void>((res, rej) => {
    ws.onopen = () => res();
    ws.onerror = () => rej(new Error('ws açılamadı'));
  });
  const send = (m: ClientMsg) => {
    const raw = encode(m);
    if (raw) ws.send(raw);
  };

  const t0 = Date.now();
  while (!frames.length && Date.now() - t0 < 15000) await sleep(50);
  check(states[0] !== undefined, `ilk durum mesajı: ${states[0]}`);
  check(frames.length > 0, `ilk kare ${Date.now() - t0} ms içinde`);
  if (!frames.length) return;
  const frame = jpegSize(frames[0].buf) as Size;
  check(!!frame && frame.width > 0, `kare JPEG ${frame?.width}x${frame?.height}, ${Math.round(frames[0].size / 1024)} KB`);
  writeFileSync(`${SHOTS}/live_frame_first.jpg`, Buffer.from(frames[0].buf));

  // Sayfa hareketsizken CDP kare göndermeyebilir; kaydırarak kare akışını ölç.
  const n0 = frames.length;
  const m0 = Date.now();
  for (let i = 0; i < 10; i++) {
    send({ type: 'scroll', dy: i % 2 ? -120 : 120 });
    await sleep(200);
  }
  const secs = (Date.now() - m0) / 1000;
  const got = frames.length - n0;
  const avg = frames.slice(n0).reduce((a, f) => a + f.size, 0) / Math.max(1, got);
  console.log(`     kaydırma sırasında ${got} kare / ${secs.toFixed(1)} sn = ${(got / secs).toFixed(1)} kare/sn, ort. ${Math.round(avg / 1024)} KB`);
  console.log(`     (form 900 px'e sığıyor; kaydırma sayfayı değiştirmezse CDP kare göndermez)`);
  await sleep(500);

  // Telefon sahneleri: dikey (üst/alt letterbox) ve yatay; 1x ve 2x yakınlaştırma.
  const cases: { name: string; stage: Size; zoom: Zoom; el: string }[] = [
    { name: 'dikey 411x620, 1x, first_name', stage: { width: 411, height: 620 }, zoom: { scale: 1, tx: 0, ty: 0 }, el: 'first_name' },
    { name: 'dikey 411x620, 2x+öteleme, email', stage: { width: 411, height: 620 }, zoom: { scale: 2, tx: 150, ty: 40 }, el: 'email' },
    { name: 'yatay 900x380, 1x, submit_app', stage: { width: 900, height: 380 }, zoom: { scale: 1, tx: 0, ty: 0 }, el: 'submit_app' },
  ];
  for (const c of cases) {
    const before = await getJson(`/__check/page/${SID}`);
    const t = await getJson(`/__check/target/${SID}/${c.el}`);
    const nx = (t.x + t.w / 2) / t.vw;
    const ny = (t.y + t.h / 2) / t.vh;
    // Ekrandaki nokta: kare yerleşimi + yakınlaştırma ileri dönüşümü (kullanıcının parmağı).
    const r = fitRect(c.stage, frame);
    const px = r.x + nx * r.width;
    const py = r.y + ny * r.height;
    const cx = c.stage.width / 2;
    const cy = c.stage.height / 2;
    const sx = cx + c.zoom.tx + c.zoom.scale * (px - cx);
    const sy = cy + c.zoom.ty + c.zoom.scale * (py - cy);
    const p = mapTap(sx, sy, c.stage, frame, c.zoom);
    if (!p) {
      check(false, `${c.name}: dokunma görüntü dışına düştü`);
      continue;
    }
    send({ type: 'tap', x: p.x, y: p.y });
    await sleep(500);
    const after = await getJson(`/__check/page/${SID}`);
    const tap = after.taps[after.taps.length - 1];
    const hit = after.taps.length > before.taps.length && tap?.id === c.el;
    check(hit, `${c.name}: ekran (${sx.toFixed(0)},${sy.toFixed(0)}) -> (${p.x},${p.y}) -> sayfada ${tap ? `${tap.id} @${tap.x},${tap.y}` : 'tıklama yok'}`);
    if (c.el === 'first_name') {
      check(after.focused === 'first_name', `odak first_name (${after.focused})`);
      send({ type: 'text', value: 'Deneme' });
      send({ type: 'key', key: 'Backspace' });
      await sleep(400);
      const v = await getJson(`/__check/page/${SID}`);
      check(v.first_name === 'Denem', `metin + Backspace: "${v.first_name}" ("Denem" bekleniyor)`);
      send({ type: 'key', key: 'Tab' });
      await sleep(300);
      const f = await getJson(`/__check/page/${SID}`);
      check(f.focused === 'last_name', `Tab sonrası odak: ${f.focused}`);
    }
    if (c.el === 'submit_app') check(after.submitClicks > before.submitClicks, `fixture gönder butonu sayacı ${after.submitClicks} (yerel fixture, gerçek gönderim yok)`);
  }
  // Letterbox payına dokunma gönderilmez.
  check(mapTap(205, 5, { width: 411, height: 620 }, frame) === null, 'letterbox payı dokunması yok sayılıyor');

  await sleep(600);
  const last = frames[frames.length - 1];
  writeFileSync(`${SHOTS}/live_frame_after.jpg`, Buffer.from(last.buf));
  const span = (last.t - frames[0].t) / 1000;
  console.log(`     toplam ${frames.length} kare / ${span.toFixed(1)} sn (değişiklik oldukça gelir); durumlar: ${states.join(', ')}`);
  check(frames.length >= 5, 'etkileşim sırasında yeni kareler geldi');
  ws.close();
}

main()
  .catch((e) => {
    fails.push(String(e));
    console.error(e);
  })
  .finally(() => {
    if (fails.length) {
      console.error(`HATALAR: ${fails.join(' | ')}`);
      process.exit(1);
    }
    process.exit(0);
  });
