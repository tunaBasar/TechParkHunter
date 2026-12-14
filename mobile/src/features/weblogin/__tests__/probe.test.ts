import { describe, expect, it } from '@jest/globals';
import { sessionDecision } from '../nav';
import { serverLine } from '@/features/platforms/status';

// member_url yöntemi; adresler sites.py ile aynı (2026-12-14 curl ile doğrulandı).
const SITES = {
  linkedin: { login_url: 'https://www.linkedin.com/login', member_url: 'https://www.linkedin.com/feed/', session_cookies: ['li_at'] },
  indeed: { login_url: 'https://secure.indeed.com/auth', member_url: 'https://myjobs.indeed.com/applied' },
  youthall: { login_url: 'https://www.youthall.com/youth/login/', member_url: 'https://www.youthall.com/tr/youth/applications/' },
  toptalent: { login_url: 'https://toptalent.co/', member_url: 'https://toptalent.co/basvurularim' },
  techcareer: { login_url: 'https://www.techcareer.net/auth/sign-in', member_url: null },
};

describe('sessionDecision', () => {
  it('oturumsuz yönlendirmeler oturum yok', () => {
    expect(sessionDecision(SITES.youthall, { url: 'https://www.youthall.com/login' })).toBe('not_logged_in');
    expect(sessionDecision(SITES.toptalent, { url: 'https://toptalent.co/Home/Index?ReturnUrl=%2Fbasvurularim' })).toBe('not_logged_in');
    expect(sessionDecision(SITES.linkedin, { url: 'https://www.linkedin.com/uas/login?session_redirect=x' })).toBe('not_logged_in');
  });
  it('kanıt varken bağlı: üye sayfasında kaldı, form yok, yerleşti, çerez var', () => {
    expect(sessionDecision(SITES.youthall, { url: SITES.youthall.member_url, settled: true })).toBe('logged_in');
    expect(sessionDecision(SITES.toptalent, { url: SITES.toptalent.member_url, settled: true })).toBe('logged_in');
    expect(sessionDecision(SITES.linkedin, { url: SITES.linkedin.member_url, settled: true, cookie: true })).toBe('logged_in');
  });
  it('tanımlı oturum çerezi yoksa bağlı değil', () => {
    expect(sessionDecision(SITES.linkedin, { url: SITES.linkedin.member_url, settled: true, cookie: false })).toBe('not_logged_in');
    expect(sessionDecision(SITES.linkedin, { url: SITES.linkedin.member_url, settled: true })).toBe('unknown');
  });
  it('sayfa yerleşmeden ya da üye sayfası dışına gidince karar yok', () => {
    expect(sessionDecision(SITES.youthall, { url: SITES.youthall.member_url })).toBe('unknown');
    expect(sessionDecision(SITES.youthall, { url: 'https://www.youthall.com/', settled: true })).toBe('unknown');
  });
  it('member_url yoksa hep bilinmiyor', () => {
    expect(sessionDecision(SITES.techcareer, { url: 'https://www.techcareer.net/', settled: true })).toBe('unknown');
    expect(sessionDecision(SITES.techcareer, { url: 'https://www.techcareer.net/', password: true })).toBe('unknown');
  });
  it('doğrulama sayfası blocked', () => {
    expect(sessionDecision(SITES.linkedin, { url: 'https://www.linkedin.com/checkpoint/challenge/x' })).toBe('blocked');
    expect(sessionDecision(SITES.toptalent, { url: SITES.toptalent.member_url, title: 'Just a moment...', settled: true })).toBe('blocked');
  });
  it('check=none sitede sunucu satırı', () => {
    expect(serverLine({ server_reachable: true, check: 'none' }, undefined)?.text).toBe('Oturum telefonda kontrol edilir');
  });
});
