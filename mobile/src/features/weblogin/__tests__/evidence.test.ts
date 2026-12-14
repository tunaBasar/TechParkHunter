import { describe, expect, it } from '@jest/globals';
import { probeFromMessage, sessionDecision } from '../nav';

// Kullanıcı hatası: Techcareer açılmadan "bağlandı", Toptalent ana sayfası "bağlandı".
const TOPTALENT = { login_url: 'https://toptalent.co/', member_url: 'https://toptalent.co/basvurularim' };
const TECHCAREER = { login_url: 'https://www.techcareer.net/auth/sign-in', member_url: null };

describe('adres değişimi kanıt değil', () => {
  it('Toptalent ana sayfası açılınca bağlı sayılmaz', () => {
    expect(sessionDecision(TOPTALENT, { url: 'https://toptalent.co/', settled: true })).not.toBe('logged_in');
    expect(probeFromMessage(TOPTALENT, { url: 'https://toptalent.co/', settled: true })).not.toBe('logged_in');
  });
  it('Techcareer girişten ana sayfaya geçmek bağlı sayılmaz', () => {
    expect(sessionDecision(TECHCAREER, { url: 'https://www.techcareer.net/', settled: true })).toBe('unknown');
    expect(probeFromMessage(TECHCAREER, { timeout: true, navs: [TECHCAREER.login_url, 'https://www.techcareer.net/'] })).toBe('unknown');
  });
});
