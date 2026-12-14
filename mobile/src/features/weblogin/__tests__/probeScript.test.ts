// Gerçek yoklama betiği jsdom'da çalıştırılır. Kariyer.net fikstürleri: oturumsuz (2026-12-14 curl), oturumlu ve
// karışık (sentetik, sitenin paketindeki başlık şablonundan). Kişi sahtedir.
import fs from 'fs';
import { JSDOM } from 'jsdom';
import path from 'path';
import { INJECT_PROBE, injectMarkers, markerVerdict, probeVerdict, sessionVerdict, toProbeMsg, type MarkerCheck } from '../nav';

const MC: MarkerCheck = {
  url: 'https://www.kariyer.net/',
  logged_out: [
    { name: 'not_login_area', selector: '[data-test="main-menu-not-login-container"]' },
    { name: 'login_link', selector: 'a[href="/aday/giris"]' },
    { name: 'login_text', text: 'giris yap / uye ol' },
  ],
  logged_in: [
    { name: 'profile_area', selector: '[data-test="main-menu-profile-container"],[data-test="main-menu-mobile-profile-container"]' },
    { name: 'logout_button', selector: '[data-test="main-menu-logout"]' },
    { name: 'account_link', selector: 'a[href="/hesabim"]' },
  ],
};
const YOUTHALL = { login_url: 'https://www.youthall.com/youth/login/', member_url: 'https://www.youthall.com/tr/youth/applications/' };
const ME = 'https://www.youthall.com/tr/me/deniz/applied';

const fixture = (n: string) => fs.readFileSync(path.join(__dirname, 'fixtures', n), 'utf8');

// jsdom yerleşim yapmaz: boyut data-w/data-h ile verilir; innerText yok, textContent kullanılır. Saat sanal.
function run(html: string, script: string, ms: number, url = 'https://www.kariyer.net/'): Record<string, unknown>[] {
  const dom = new JSDOM(html, { url, runScripts: 'outside-only' });
  const w = dom.window as unknown as Record<string, any>;
  w.Element.prototype.getBoundingClientRect = function (this: Element) {
    const wd = Number(this.getAttribute('data-w') ?? 100);
    const h = Number(this.getAttribute('data-h') ?? 20);
    return { width: wd, height: h, top: 0, left: 0, bottom: h, right: wd, x: 0, y: 0 };
  };
  Object.defineProperty(w.HTMLElement.prototype, 'innerText', { get(this: HTMLElement) { return this.textContent ?? ''; }, configurable: true });
  let now = 0;
  const q: { at: number; fn: () => void }[] = [];
  w.setTimeout = (fn: () => void, d = 0) => q.push({ at: now + d, fn });
  w.Date.now = () => now;
  const out: Record<string, unknown>[] = [];
  w.ReactNativeWebView = { postMessage: (s: string) => out.push(JSON.parse(s)) };
  w.eval(script);
  w.document.dispatchEvent(new w.Event('DOMContentLoaded'));
  while (q.length) {
    q.sort((x, y) => x.at - y.at);
    const t = q.shift()!;
    if (t.at > ms) break;
    now = t.at;
    t.fn();
  }
  return out;
}
const final = (o: Record<string, unknown>[]) => o.filter((m) => m.interim !== true).pop() ?? null;

describe('Kariyer.net ana sayfa işaretleri', () => {
  it('oturumsuz fikstür: oturum yok', () => {
    const m = final(run(fixture('kariyernet_logged_out.html'), injectMarkers(MC), 12_000));
    expect(m?.markers_out).toEqual(['not_login_area', 'login_link', 'login_text']);
    expect(m?.markers_in).toEqual([]);
    expect(markerVerdict(MC, toProbeMsg(m))).toEqual({ result: 'not_logged_in', reason: 'markers_out' });
  });
  it('sentetik oturumlu fikstür: oturum açık', () => {
    const m = final(run(fixture('kariyernet_logged_in.html'), injectMarkers(MC), 12_000));
    expect(m?.markers_in).toEqual(['profile_area', 'logout_button', 'account_link']);
    expect(m?.markers_out).toEqual([]);
    expect(probeVerdict({ login_url: 'https://www.kariyer.net/aday/giris', member_url: null, marker_check: MC }, m)).toEqual({ result: 'logged_in', reason: 'ok' });
  });
  it('karışık fikstür: bilinmiyor', () => {
    const m = final(run(fixture('kariyernet_mixed.html'), injectMarkers(MC), 12_000));
    expect(markerVerdict(MC, toProbeMsg(m))).toEqual({ result: 'unknown', reason: 'markers_mixed' });
  });
  it('işaret yoksa ve giriş yönlendirmesinde', () => {
    expect(markerVerdict(MC, { url: 'https://www.kariyer.net/', settled: true })).toEqual({ result: 'unknown', reason: 'no_markers' });
    expect(markerVerdict(MC, { url: 'https://www.kariyer.net/aday/giris', settled: true, markers_in: ['account_link'] }).result).toBe('not_logged_in');
    expect(markerVerdict(MC, null).reason).toBe('timeout');
  });
});

describe('doğrulama yalnız görünürse', () => {
  const page = (extra: string) => `<html><body><h1>Başvurularım</h1>${extra}</body></html>`;
  it('görünmez reCAPTCHA ve rozet olan üye sayfası oturum açık', () => {
    const html = page(
      '<iframe src="https://www.google.com/recaptcha/api2/anchor?size=invisible" data-w="256" data-h="60"></iframe>' +
        '<div class="grecaptcha-badge"><iframe src="https://www.google.com/recaptcha/api2/anchor?k=x" data-w="256" data-h="60"></iframe></div>' +
        '<div class="cf-turnstile" data-w="0" data-h="0"></div>',
    );
    const m = final(run(html, INJECT_PROBE, 12_000));
    expect(m?.challenge).toBe(false);
    expect(sessionVerdict(YOUTHALL, toProbeMsg({ ...m, url: ME }))).toEqual({ result: 'logged_in', reason: 'ok' });
  });
  it('görünür captcha: doğrulama', () => {
    const m = final(run(page('<iframe src="https://www.google.com/recaptcha/api2/bframe?k=x" data-w="300" data-h="400"></iframe>'), INJECT_PROBE, 12_000));
    expect(m?.challenge).toBe(true);
    expect(sessionVerdict(YOUTHALL, toProbeMsg({ ...m, url: ME })).result).toBe('blocked');
  });
});

describe('ara durum ve zaman aşımı', () => {
  it('betik 1,5 sn arayla ara durum yollar', () => {
    const o = run('<html><body><h1>Profil</h1></body></html>', INJECT_PROBE, 6_000);
    expect(o.length).toBeGreaterThanOrEqual(2);
    expect(o.every((m) => m.interim === true && m.settled === false)).toBe(true);
  });
  it('yerleşmeyen ama üye alanında ara durum yollayan sayfa oturum açık', () => {
    const last = { k: 'probe', url: ME, title: 'Youthall', password: false, challenge: false, email: false, form: false, settled: false, interim: true };
    // HiddenPage zaman aşımında son ara durumu verir.
    expect(probeVerdict(YOUTHALL, { ...last, timeout: true, navs: [YOUTHALL.member_url, ME] })).toEqual({ result: 'logged_in', reason: 'ok' });
    expect(probeVerdict(YOUTHALL, { ...last, form: true, timeout: true }).result).toBe('not_logged_in');
    expect(probeVerdict(YOUTHALL, { ...last, url: 'https://www.youthall.com/login?next=/tr', timeout: true }).result).toBe('not_logged_in');
  });
  it('hiç mesaj gelmeyen sayfa bilinmiyor', () => {
    expect(probeVerdict(YOUTHALL, null)).toEqual({ result: 'unknown', reason: 'timeout' });
    expect(probeVerdict(YOUTHALL, { timeout: true, navs: [YOUTHALL.member_url] })).toEqual({ result: 'unknown', reason: 'timeout' });
  });
});
