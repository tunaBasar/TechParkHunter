import { describe, expect, it } from '@jest/globals';
import { routeFor } from '../links';

describe('routeFor', () => {
  it('geçerli yollar', () => {
    expect(routeFor({ url: '/ilan/abc-123' })).toBe('/ilan/abc-123');
    expect(routeFor({ url: '/canli/3f2a9c' })).toBe('/');
    expect(routeFor({ url: '/kuyruk' })).toBe('/kuyruk');
    expect(routeFor({ url: '/ilan/9?x=1' })).toBe('/ilan/9');
    expect(routeFor({ url: '/kaynaklar' })).toBe('/kaynaklar');
  });
  it('eski yollar yeni ekrana düşer', () => {
    expect(routeFor({ url: '/onay' })).toBe('/kuyruk');
    expect(routeFor('/onay/')).toBe('/kuyruk');
    expect(routeFor({ url: '/platformlar' })).toBe('/kaynaklar');
  });
  it('geçersizler reddedilir', () => {
    for (const u of ['https://evil.example/ilan/1', '/ayarlar', '/ilan/', '/ilan/../x', '//evil', 'javascript:alert(1)', '', null, 5, '/tarayici', '/toplu']) {
      expect(routeFor({ url: u })).toBeNull();
    }
    expect(routeFor(undefined)).toBeNull();
  });
});
