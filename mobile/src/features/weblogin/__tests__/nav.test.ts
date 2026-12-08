import { describe, expect, it } from '@jest/globals';
import { baseDomain, decideNav, isLoginUrl, loadErrorText, looksLoggedIn, parsePageMsg, phoneCheckResult } from '../nav';

describe('decideNav', () => {
  it('http(s) ve about:blank geçer', () => {
    for (const u of ['https://www.linkedin.com/feed/', 'http://localhost:8000/x', 'about:blank', 'data:text/html,hi']) expect(decideNav(u).allow).toBe(true);
  });
  it('uygulama şemaları engellenir (beyaz ekranın nedeni)', () => {
    for (const u of [
      'intent://www.linkedin.com/feed/#Intent;scheme=https;package=com.linkedin.android;end',
      'linkedin://profile',
      'voyager://feed',
      'market://details?id=com.linkedin.android',
      'indeed://jobs',
      'mailto:a@b.c',
      'javascript:void(0)',
      '',
    ]) expect(decideNav(u)).toEqual({ allow: false, reason: 'scheme' });
  });
  it('mağaza sayfası https olsa da engellenir', () => {
    expect(decideNav('https://play.google.com/store/apps/details?id=com.linkedin.android')).toEqual({ allow: false, reason: 'app' });
  });
});

describe('giriş algılama', () => {
  const L = 'https://www.linkedin.com/login';
  it('giriş/doğrulama sayfaları beklemede', () => {
    expect(looksLoggedIn(L, L)).toBe(false);
    expect(looksLoggedIn(L, 'https://www.linkedin.com/checkpoint/lg/login-submit')).toBe(false);
    expect(looksLoggedIn(L, 'https://www.linkedin.com/checkpoint/challenge/abc')).toBe(false);
    expect(looksLoggedIn(L, 'about:blank')).toBe(false);
    expect(looksLoggedIn(L, 'https://accounts.google.com/o/oauth2')).toBe(false);
  });
  it('site alanında oturumlu sayfa = bağlandı', () => {
    expect(looksLoggedIn(L, 'https://www.linkedin.com/feed/')).toBe(true);
    expect(looksLoggedIn(L, 'https://tr.linkedin.com/in/me')).toBe(true);
    expect(looksLoggedIn('https://secure.indeed.com/auth', 'https://tr.indeed.com/')).toBe(true);
    expect(looksLoggedIn('https://www.kariyer.net/aday/giris', 'https://www.kariyer.net/')).toBe(true);
    expect(looksLoggedIn('https://www.kariyer.net/aday/giris', 'https://www.kariyer.net/aday/giris?x=1')).toBe(false);
  });
  it('başka alan bağlandı sayılmaz', () => {
    expect(looksLoggedIn(L, 'https://example.com/')).toBe(false);
    expect(baseDomain('www.example.com.tr')).toBe('example.com.tr');
  });
  it('isLoginUrl sunucu işaretleriyle aynı', () => {
    expect(isLoginUrl('https://www.linkedin.com/authwall?x')).toBe(true);
    expect(isLoginUrl('https://www.linkedin.com/feed/')).toBe(false);
  });
});

describe('telefonda oturum kontrolü', () => {
  const C = 'https://tr.indeed.com/account/view';
  it('sonuçlar', () => {
    expect(phoneCheckResult(C, 'https://tr.indeed.com/account/view', 'Hesap')).toBe('logged_in');
    expect(phoneCheckResult(C, 'https://secure.indeed.com/auth?continue=x', 'Giriş')).toBe('not_logged_in');
    expect(phoneCheckResult(C, C, 'Ek Doğrulama Gerekiyor')).toBe('blocked');
    expect(phoneCheckResult(C, 'https://other.example/', '')).toBe('unknown');
  });
});

describe('yardımcılar', () => {
  it('parsePageMsg', () => {
    expect(parsePageMsg('{"ua":"x","url":"https://a.b/","empty":true}')).toEqual({ ua: 'x', url: 'https://a.b/', title: undefined, empty: true });
    expect(parsePageMsg('nope')).toBeNull();
  });
  it('loadErrorText', () => {
    expect(loadErrorText('net::ERR_INTERNET_DISCONNECTED')).toMatch(/İnternet/);
    expect(loadErrorText(undefined, 403)).toMatch(/403/);
    expect(loadErrorText(undefined, 502)).toMatch(/yanıt vermiyor/);
    expect(loadErrorText('net::ERR_UNKNOWN_URL_SCHEME')).toMatch(/uygulamaya/);
  });
});
