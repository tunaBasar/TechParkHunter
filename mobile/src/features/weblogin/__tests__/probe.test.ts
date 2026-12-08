import { describe, expect, it } from '@jest/globals';
import { probeResult } from '../nav';
import { serverLine } from '@/features/platforms/status';

// Yerel fikstürler: gizli WebView'ın login_url açtıktan sonra bildirdiği durumlar.
const SITES = {
  linkedin: 'https://www.linkedin.com/login',
  indeed: 'https://secure.indeed.com/auth',
  kariyernet: 'https://www.kariyer.net/aday/giris',
  youthall: 'https://www.youthall.com/youth/login/',
  secretcv: 'https://www.secretcv.com/giris-yap',
};

describe('probeResult (her site için login_url yöntemi)', () => {
  it('giriş formu görünüyorsa oturum yok', () => {
    for (const u of Object.values(SITES)) expect(probeResult(u, { url: u, password: true })).toBe('not_logged_in');
  });
  it('giriş sayfasından uzaklaştırıldıysa oturum açık', () => {
    expect(probeResult(SITES.linkedin, { url: 'https://www.linkedin.com/feed/' })).toBe('logged_in');
    expect(probeResult(SITES.indeed, { url: 'https://tr.indeed.com/' })).toBe('logged_in');
    expect(probeResult(SITES.kariyernet, { url: 'https://www.kariyer.net/' })).toBe('logged_in');
    expect(probeResult(SITES.secretcv, { url: 'https://www.secretcv.com/' })).toBe('logged_in');
  });
  it('sayfada kalıp çıkış bağlantısı gösterirse oturum açık', () => {
    expect(probeResult(SITES.secretcv, { url: SITES.secretcv, logout: true })).toBe('logged_in');
  });
  it('yönlendirme yok, form yok: bilinmiyor; doğrulama sayfası: blocked', () => {
    expect(probeResult(SITES.youthall, { url: SITES.youthall })).toBe('unknown');
    expect(probeResult(SITES.indeed, { url: SITES.indeed, title: 'Just a moment...', password: true })).toBe('blocked');
    expect(probeResult(SITES.linkedin, { url: 'https://www.linkedin.com/checkpoint/challenge/x' })).toBe('not_logged_in');
  });
  it('check=none sitede sunucu satırı', () => {
    expect(serverLine({ server_reachable: true, check: 'none' }, undefined)?.text).toBe('Oturum telefonda kontrol edilir');
  });
});
