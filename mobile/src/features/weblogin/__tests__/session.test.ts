import { describe, expect, it, jest } from '@jest/globals';
import { checkSession as check0 } from '../session';

const noCookie = async (_u: string[], n?: string[]) => (n?.length ? false : undefined);
const checkSession: typeof check0 = (s, load, alive) => check0(s, load, alive, noCookie);

// "Girişi tamamladım" ve Platformlar aynı kontrolü çağırır: kanıt yoksa bağlanmaz.
const site = (member: string | null, cookies: string[] = []) => ({ login_url: 'https://toptalent.co/', member_url: member, session_cookies: cookies, cookie_urls: ['https://toptalent.co'] });

describe('checkSession', () => {
  it('member_url yoksa sayfa açılmaz, bilinmiyor', async () => {
    const load = jest.fn(async () => ({ url: 'https://toptalent.co/', settled: true }));
    expect(await checkSession(site(null), load)).toBe('unknown');
    expect(load).not.toHaveBeenCalled();
  });
  it('üye sayfasını açar; giriş yönlendirmesinde oturum yok', async () => {
    const load = jest.fn(async (_u: string) => ({ url: 'https://toptalent.co/Home/Index?ReturnUrl=%2Fbasvurularim', settled: true }));
    expect(await checkSession(site('https://toptalent.co/basvurularim'), load)).toBe('not_logged_in');
    expect(load.mock.calls[0][0]).toBe('https://toptalent.co/basvurularim');
  });
  it('zaman aşımında bağlanmaz', async () => {
    expect(await checkSession(site('https://toptalent.co/basvurularim'), async () => null)).toBe('unknown');
  });
  it('kanıt varsa bağlı; tanımlı çerez yoksa değil', async () => {
    const ok = async () => ({ url: 'https://toptalent.co/basvurularim', settled: true });
    expect(await checkSession(site('https://toptalent.co/basvurularim'), ok)).toBe('logged_in');
    expect(await checkSession(site('https://toptalent.co/basvurularim', ['x']), ok)).toBe('not_logged_in');
  });
});
