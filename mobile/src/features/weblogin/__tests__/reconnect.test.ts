import { describe, expect, it } from '@jest/globals';
import { isChallengeUrl, phoneCheckResult, probeFromMessage, probeResult } from '../nav';
import { canSendCookies } from '../cookies';
import { connectButton, phoneLine, serverLine } from '@/features/platforms/status';

// "Neden yeniden giriş istiyor" teşhisi: oturum hakkında bilgi vermeyen durumlar "oturum yok" sayılmaz.
const LI = 'https://www.linkedin.com/login';
const IN = 'https://secure.indeed.com/auth';

describe('yanlış "oturum yok" üreten durumlar', () => {
  it('LinkedIn güvenlik doğrulaması (/checkpoint/challenge) doğrulama ister, oturum yok değil', () => {
    expect(probeResult(LI, { url: 'https://www.linkedin.com/checkpoint/challenge/AgE?x=1' })).toBe('blocked');
    expect(probeResult(LI, { url: LI, title: 'Security Verification | LinkedIn', password: true })).toBe('blocked');
    expect(phoneCheckResult('https://www.linkedin.com/feed/', 'https://www.linkedin.com/checkpoint/challenge/x', '')).toBe('blocked');
    // Giriş gönderimi ara sayfası doğrulama değildir.
    expect(isChallengeUrl('https://www.linkedin.com/checkpoint/lg/login-submit')).toBe(false);
  });
  it('Cloudflare kontrolü: başlık, adres ya da sayfadaki kutu', () => {
    expect(probeResult(IN, { url: IN, title: 'Just a moment...' })).toBe('blocked');
    expect(probeResult(IN, { url: `${IN}?__cf_chl_tk=abc` })).toBe('blocked');
    expect(probeResult(IN, { url: IN, title: 'secure.indeed.com', challenge: true, password: false })).toBe('blocked');
  });
  it('zaman aşımı, yükleme hatası, sunucu hatası: bilinmiyor; 403/429/999: doğrulama', () => {
    expect(probeFromMessage(LI, null)).toBe('unknown');
    expect(probeFromMessage(LI, { error: true })).toBe('unknown');
    expect(probeFromMessage(LI, { url: LI, status: 999, error: true })).toBe('blocked');
    expect(probeFromMessage(IN, { url: IN, status: 403, password: true })).toBe('blocked');
    expect(probeFromMessage(IN, { url: IN, status: 503, password: true })).toBe('unknown');
  });
  it('başka alana yönlendirme (mobil, uygulama, onay sayfası): bilinmiyor', () => {
    expect(probeResult(LI, { url: 'https://consent.google.com/ml?x', password: true })).toBe('unknown');
    expect(probeResult(LI, { url: 'https://lnkd.in/abc' })).toBe('unknown');
  });
  it('Indeed e-posta önce formu: şifre alanı yok, aynı adres: bilinmiyor', () => {
    expect(probeResult(IN, { url: `${IN}?hl=tr` })).toBe('unknown');
  });
  it('gerçekten oturum yok: görünür şifre alanı ya da authwall', () => {
    expect(probeFromMessage(LI, { url: LI, title: 'LinkedIn Login', password: true })).toBe('not_logged_in');
    expect(probeResult(LI, { url: 'https://www.linkedin.com/authwall?trk=x' })).toBe('not_logged_in');
    expect(probeResult(LI, { url: 'https://www.linkedin.com/feed/' })).toBe('logged_in');
  });
});

describe('güncelleme sonrası "bağlı değil" (kök neden: tek anlık görüntü)', () => {
  it('giriş ekranıyla aynı kanıt: yönlendirme zincirinde oturumlu adres -> açık', () => {
    // LinkedIn: /login -> /feed, ardından voyager:// ile uygulamaya geçiş engellenir, sayfa girişte kalır.
    expect(probeFromMessage(LI, { url: LI, title: '', navs: [LI, 'https://www.linkedin.com/feed/'] })).toBe('logged_in');
    // Indeed: /auth birkaç saniye sonra JS ile yönlendirir; zaman aşımında bile zincir kanıttır.
    expect(probeFromMessage(IN, { timeout: true, navs: [IN, 'https://tr.indeed.com/'] })).toBe('logged_in');
  });
  it('zincirdeki giriş ve doğrulama adresleri kanıt değildir', () => {
    expect(probeFromMessage(IN, { url: IN, navs: [`${IN}?hl=tr`, 'https://secure.indeed.com/account/login'] })).toBe('unknown');
    expect(probeFromMessage(LI, { url: LI, navs: ['https://www.linkedin.com/checkpoint/challenge/x'] })).toBe('blocked');
    expect(probeFromMessage(LI, { url: LI, password: true, navs: ['https://www.linkedin.com/feed/'] })).toBe('not_logged_in');
  });
  it('Indeed e-posta formu: ancak 9 sn bekleyip yönlendirme olmazsa oturum yok', () => {
    expect(probeFromMessage(IN, { url: IN, email: true, settled: false })).toBe('unknown');
    expect(probeFromMessage(IN, { url: IN, email: true, settled: true })).toBe('not_logged_in');
  });
});

describe('Bağlan düğmesi', () => {
  it('yalnız oturum gerçekten yoksa birincil', () => {
    expect(connectButton('not_logged_in', false)).toEqual({ primary: true, title: 'Bağlan' });
    expect(connectButton('unknown', false).primary).toBe(false);
    expect(connectButton('checking', false).primary).toBe(false);
    expect(connectButton(undefined, false).primary).toBe(false);
    expect(connectButton('blocked', false)).toEqual({ primary: false, title: 'Aç ve doğrula' });
    expect(connectButton('logged_in', false)).toEqual({ primary: false, title: 'Yeniden bağlan' });
    expect(connectButton(undefined, false, false).primary).toBe(true);
  });
  it('bilinmiyor durumu "oturum yok" demez', () => {
    expect(phoneLine({ server_reachable: false }, 'unknown').text).not.toMatch(/oturum yok/);
  });
});

describe('LinkedIn çerezleri sunucuya gitmez', () => {
  it('genel kural: server_reachable false ya da yalnız telefon sitesi', () => {
    expect(canSendCookies({ site: 'linkedin', server_reachable: true })).toBe(false);
    expect(canSendCookies({ site: 'indeed', server_reachable: true })).toBe(false);
    expect(canSendCookies({ site: 'kariyernet', server_reachable: false })).toBe(false);
    expect(canSendCookies({ site: 'kariyernet', server_reachable: true })).toBe(true);
  });
  it('Platformlar: LinkedIn için sunucu satırı yok', () => {
    const st = { site: 'linkedin', cookies_present: true, needs_reconnect: true, last_check: null };
    expect(serverLine({ site: 'linkedin', server_reachable: true, check: 'server' }, st)).toBeNull();
    expect(serverLine({ site: 'kariyernet', server_reachable: true, check: 'server' }, { ...st, site: 'kariyernet' })).not.toBeNull();
  });
});
