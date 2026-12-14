import { describe, expect, it } from '@jest/globals';
import { isChallengeUrl, probeFromMessage, sessionDecision } from '../nav';
import { canSendCookies } from '../cookies';
import { connectButton, phoneLine, serverLine } from '@/features/platforms/status';

// Oturum hakkında bilgi vermeyen durumlar "oturum yok" da "oturum açık" da sayılmaz.
const LI = { login_url: 'https://www.linkedin.com/login', member_url: 'https://www.linkedin.com/feed/', session_cookies: ['li_at'] };
const IN = { login_url: 'https://secure.indeed.com/auth', member_url: 'https://myjobs.indeed.com/applied' };
const M = IN.member_url;

describe('doğrulama ve hata', () => {
  it('LinkedIn güvenlik doğrulaması blocked', () => {
    expect(sessionDecision(LI, { url: 'https://www.linkedin.com/checkpoint/challenge/AgE?x=1' })).toBe('blocked');
    expect(sessionDecision(LI, { url: LI.member_url, title: 'Security Verification | LinkedIn', password: true })).toBe('blocked');
    expect(isChallengeUrl('https://www.linkedin.com/checkpoint/lg/login-submit')).toBe(false);
  });
  it('Cloudflare: başlık, adres ya da kutu', () => {
    expect(sessionDecision(IN, { url: M, title: 'Just a moment...' })).toBe('blocked');
    expect(sessionDecision(IN, { url: `${M}?__cf_chl_tk=abc` })).toBe('blocked');
    expect(sessionDecision(IN, { url: M, challenge: true, settled: true })).toBe('blocked');
  });
  it('zaman aşımı, yükleme ve sunucu hatası bilinmiyor; 403/429/999 doğrulama', () => {
    expect(probeFromMessage(LI, null)).toBe('unknown');
    expect(probeFromMessage(LI, { error: true })).toBe('unknown');
    expect(probeFromMessage(LI, { url: LI.member_url, status: 999, error: true })).toBe('blocked');
    expect(probeFromMessage(IN, { url: M, status: 403 })).toBe('blocked');
    expect(probeFromMessage(IN, { url: M, status: 503, settled: true })).toBe('unknown');
  });
  it('başka alana yönlendirme bilinmiyor', () => {
    expect(sessionDecision(LI, { url: 'https://consent.google.com/ml?x', settled: true })).toBe('unknown');
  });
  it('oturum yok: giriş yönlendirmesi ya da görünür form', () => {
    expect(sessionDecision(LI, { url: 'https://www.linkedin.com/uas/login?session_redirect=x' })).toBe('not_logged_in');
    expect(sessionDecision(IN, { url: 'https://secure.indeed.com/account/login?continue=x' })).toBe('not_logged_in');
    expect(sessionDecision(IN, { url: M, password: true })).toBe('not_logged_in');
    expect(sessionDecision(IN, { url: M, email: true, form: true, settled: true })).toBe('not_logged_in');
    expect(probeFromMessage(IN, { timeout: true, navs: [M, 'https://secure.indeed.com/account/login?continue=x'] })).toBe('not_logged_in');
  });
  it('zincirde oturumlu adres görmek kanıt değil', () => {
    expect(probeFromMessage(IN, { timeout: true, navs: ['https://tr.indeed.com/'] })).toBe('unknown');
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
