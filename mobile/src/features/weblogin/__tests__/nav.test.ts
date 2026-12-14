import { describe, expect, it } from '@jest/globals';
import { baseDomain, decideNav, isLoginRedirect, isLoginUrl, loadErrorText, parsePageMsg } from '../nav';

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

describe('giriş adresi', () => {
  it('alan adı ailesi', () => {
    expect(baseDomain('www.example.com.tr')).toBe('example.com.tr');
  });
  it('isLoginUrl sunucu işaretleriyle aynı', () => {
    expect(isLoginUrl('https://www.linkedin.com/authwall?x')).toBe(true);
    expect(isLoginUrl('https://www.linkedin.com/feed/')).toBe(false);
  });
  it('dönüş parametreli yönlendirme giriş sayılır', () => {
    expect(isLoginRedirect('https://toptalent.co/Home/Index?ReturnUrl=%2Fbasvurularim')).toBe(true);
    expect(isLoginRedirect('https://toptalent.co/basvurularim')).toBe(false);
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
