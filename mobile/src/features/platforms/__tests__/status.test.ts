import { describe, expect, it } from '@jest/globals';
import { CookieImport, LiveSites, SiteCheck, SiteStatuses } from '@/api/schemas';
import { PHONE_ONLY_TEXT, cookieResultText, phoneLine, serverLine } from '../status';

const srv = { server_reachable: true };
const st = (reason: string | null, cookies = true) =>
  SiteStatuses.parse([{ site: 'linkedin', cookies_present: cookies, last_check: reason ? { at: '2026-12-08T10:00:00Z', logged_in: reason === 'verified' ? true : null, reason } : null }])[0];

describe('sözleşme şemaları', () => {
  it('sites: yeni alanlar ve eski sunucu varsayılanları', () => {
    const s = LiveSites.parse([
      { site: 'indeed', label: 'Indeed', login_url: 'https://secure.indeed.com/auth', cookie_urls: [], server_reachable: false, phone_collect: true, check: 'phone' },
      { site: 'linkedin', label: 'LinkedIn', login_url: 'https://www.linkedin.com/login' },
    ]);
    expect(s[0]).toMatchObject({ server_reachable: false, phone_collect: true, check: 'phone' });
    expect(s[1]).toMatchObject({ server_reachable: true, phone_collect: false, check: 'server' });
  });
  it('status/check: bilinmeyen reason reddedilir', () => {
    expect(SiteCheck.safeParse({ site: 'x', logged_in: null, reason: 'unknown' }).success).toBe(false);
    expect(SiteCheck.parse({ site: 'x', logged_in: false, reason: 'not_logged_in' }).reason).toBe('not_logged_in');
    expect(SiteStatuses.safeParse([{ site: 'x', cookies_present: false, last_check: null }]).success).toBe(true);
  });
  it('cookies yanıtı reason taşır', () => {
    expect(CookieImport.parse({ ok: true, site: 'linkedin', added: 9, logged_in: null, reason: 'error' }).reason).toBe('error');
  });
});

describe('serverLine', () => {
  it('reason metinleri', () => {
    expect(serverLine(srv, st('verified'))).toEqual({ tone: 'ok', text: 'Bağlı' });
    expect(serverLine(srv, st('not_logged_in'))?.text).toBe('Oturum açık değil, yeniden bağlan');
    expect(serverLine(srv, st('blocked'))?.text).toBe('Site sunucuyu engelliyor');
    expect(serverLine(srv, st('error'))?.text).toBe('Kontrol sırasında hata, yeniden dene');
    expect(serverLine(srv, st('no_check'))?.text).toBe('Bu site için kontrol yok');
  });
  it('kontrol yok / çerez yok', () => {
    expect(serverLine(srv, undefined)?.text).toBe('Sunucuda oturum yok, bağlan');
    expect(serverLine(srv, st(null, true))?.text).toBe('Çerezler sunucuda, henüz kontrol edilmedi');
  });
  it('sunucuya erişemeyen site (Indeed) için sunucu satırı yok', () => {
    expect(serverLine({ server_reachable: false }, st('blocked'))).toBeNull();
    expect(phoneLine({ server_reachable: false }, 'logged_in').text).toBe(PHONE_ONLY_TEXT);
  });
});

describe('cookieResultText', () => {
  it('Kaynaklar sayfasına yönlendirmez', () => {
    for (const [l, r] of [[true, 'verified'], [false, 'not_logged_in'], [null, 'error'], [null, null], [null, 'blocked']] as const) {
      expect(cookieResultText(l, r).text).not.toMatch(/Kaynaklar/);
    }
    expect(cookieResultText(true, 'verified').tone).toBe('ok');
    expect(cookieResultText(null, 'blocked').text).toBe('Sunucu: site sunucuyu engelliyor.');
  });
});

import { serverLine as _sl } from '../status';
test('needs_reconnect ve rate_limited Türkçe ve net', () => {
  const site = { server_reachable: true, check: 'server' as const };
  expect(_sl(site, { site: 'a', cookies_present: true, needs_reconnect: true, last_check: null })?.text).toMatch(/yeniden bağlan/);
  expect(_sl(site, { site: 'a', cookies_present: true, needs_reconnect: false, last_check: { at: 't', logged_in: null, reason: 'rate_limited' } })?.text).toMatch(/24 saat/);
});
