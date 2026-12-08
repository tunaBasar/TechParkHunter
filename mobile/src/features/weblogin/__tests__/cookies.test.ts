import { describe, expect, it } from '@jest/globals';
import { LiveSites, CookieImport } from '@/api/schemas';
import { buildCookiePayload, resultText } from '../cookies';

describe('buildCookiePayload', () => {
  it('cookie_urls başına çerezleri {name,value,url} listesine çevirir, HttpOnly dahil', () => {
    const p = buildCookiePayload(
      'linkedin',
      [
        { url: 'https://www.linkedin.com', jar: { li_at: { name: 'li_at', value: 'A' }, JSESSIONID: { name: 'JSESSIONID', value: '"ajax:1"' } } },
        { url: 'https://linkedin.com', jar: { bcookie: { name: 'bcookie', value: 'B' } } },
      ],
      'Mozilla/5.0 (Linux; Android 16; wv)',
    );
    expect(p).toEqual({
      site: 'linkedin',
      cookies: [
        { name: 'li_at', value: 'A', url: 'https://www.linkedin.com' },
        { name: 'JSESSIONID', value: '"ajax:1"', url: 'https://www.linkedin.com' },
        { name: 'bcookie', value: 'B', url: 'https://linkedin.com' },
      ],
      user_agent: 'Mozilla/5.0 (Linux; Android 16; wv)',
    });
  });
  it('boş değer, geçersiz ad ve tekrarlar atlanır; UA yoksa alan yok', () => {
    const p = buildCookiePayload('indeed', [
      { url: 'https://indeed.com', jar: { a: { value: '1' }, 'bad name': { name: 'bad name', value: 'x' }, empty: { name: 'empty', value: '' } } },
      { url: 'https://indeed.com', jar: { a: { name: 'a', value: '2' } } },
    ]);
    expect(p).toEqual({ site: 'indeed', cookies: [{ name: 'a', value: '1', url: 'https://indeed.com' }] });
    expect('user_agent' in p).toBe(false);
  });
});

describe('şemalar', () => {
  it('site listesi', () => {
    const r = LiveSites.parse([{ site: 'linkedin', label: 'LinkedIn', login_url: 'https://www.linkedin.com/login', cookie_urls: ['https://www.linkedin.com'] }, { site: 'x', label: null, login_url: 'https://x.com/' }]);
    expect(r[0].cookie_urls).toEqual(['https://www.linkedin.com']);
    expect(r[1]).toMatchObject({ label: '', cookie_urls: [] });
    expect(() => LiveSites.parse([{ site: 'y', login_url: 'giris' }])).toThrow();
  });
  it('çerez yanıtı: logged_in true/false/null', () => {
    expect(CookieImport.parse({ ok: true, site: 'a', added: 3, logged_in: true }).logged_in).toBe(true);
    expect(CookieImport.parse({ ok: true, site: 'a', added: 3, logged_in: false }).logged_in).toBe(false);
    expect(CookieImport.parse({ ok: true, site: 'a', added: 0, logged_in: null }).logged_in).toBeNull();
    expect(CookieImport.parse({ ok: true, site: 'a' })).toMatchObject({ added: 0, logged_in: null });
  });
  it('sonuç metinleri', () => {
    expect(resultText(true, 3).kind).toBe('ok');
    expect(resultText(false, 3).kind).toBe('warn');
    expect(resultText(null, 3).kind).toBe('info');
  });
});
