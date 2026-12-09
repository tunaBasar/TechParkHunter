import { describe, expect, it } from '@jest/globals';
import { compareVersions, isNewer, resolveApkUrl, routeFor } from '../links';

describe('routeFor', () => {
  it('geçerli yollar', () => {
    expect(routeFor({ url: '/ilan/abc-123' })).toBe('/ilan/abc-123');
    expect(routeFor({ url: '/canli/3f2a9c' })).toBe('/');
    expect(routeFor({ url: '/canli/eski?x=1' })).toBe('/');
    expect(routeFor({ url: '/onay' })).toBe('/onay');
    expect(routeFor('/onay/')).toBe('/onay');
    expect(routeFor({ url: '/ilan/9?x=1' })).toBe('/ilan/9');
    expect(routeFor({ url: '/platformlar' })).toBe('/platformlar');
  });
  it('geçersizler reddedilir', () => {
    for (const u of ['https://evil.example/ilan/1', '/ayarlar', '/ilan/', '/ilan/../x', '//evil', 'javascript:alert(1)', '', null, 5]) {
      expect(routeFor({ url: u })).toBeNull();
    }
    expect(routeFor(undefined)).toBeNull();
  });
});

describe('sürüm', () => {
  it('karşılaştırma', () => {
    expect(compareVersions('1.2.10', '1.2.9')).toBe(1);
    expect(compareVersions('1.0', '1.0.0')).toBe(0);
    expect(compareVersions('v2.0.0', '10.0.0')).toBe(-1);
    expect(compareVersions('1.0.1-beta', '1.0.0')).toBe(1);
  });
  it('isNewer', () => {
    expect(isNewer('1.0.1', '1.0.0')).toBe(true);
    expect(isNewer('1.0.0', '1.0.0')).toBe(false);
    expect(isNewer(null, '1.0.0')).toBe(false);
    expect(isNewer('1.0.0', null)).toBe(true);
  });
});

describe('resolveApkUrl', () => {
  it('göreli adresi sunucuya göre çözer', () => {
    expect(resolveApkUrl('/indir/a.apk', 'https://x.io/')).toBe('https://x.io/indir/a.apk');
    expect(resolveApkUrl('indir/a.apk', 'https://x.io')).toBe('https://x.io/indir/a.apk');
  });
  it('mutlak adrese dokunmaz', () => {
    expect(resolveApkUrl('https://y.io/a.apk', 'https://x.io')).toBe('https://y.io/a.apk');
  });
});
