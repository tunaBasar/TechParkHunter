import { describe, expect, it } from '@jest/globals';
import { firstUrl, parseShared, sharedTitle } from '../extract';

describe('firstUrl', () => {
  it('metindeki ilk http(s) adresi', () => {
    expect(firstUrl('Bak: https://www.linkedin.com/jobs/view/123/?x=1 ve https://b.com')).toBe('https://www.linkedin.com/jobs/view/123/?x=1');
  });
  it('sondaki noktalamayı atar', () => {
    expect(firstUrl('bu ilan (https://ex.com/i/1).')).toBe('https://ex.com/i/1');
    expect(firstUrl('https://ex.com/a,')).toBe('https://ex.com/a');
  });
  it('adres yoksa ya da http dışıysa null', () => {
    expect(firstUrl('merhaba')).toBeNull();
    expect(firstUrl('ftp://x.com/a javascript:alert(1)')).toBeNull();
    expect(firstUrl(null)).toBeNull();
  });
});

describe('parseShared', () => {
  it('başlık ve adres', () => {
    const r = parseShared({ text: 'Yazılım Mühendisi - Acme\nhttps://ex.com/j/9' });
    expect(r).toEqual({ url: 'https://ex.com/j/9', title: 'Yazılım Mühendisi - Acme', text: 'Yazılım Mühendisi - Acme\nhttps://ex.com/j/9' });
  });
  it('açık başlık öncelikli, webUrl kullanılır', () => {
    expect(parseShared({ webUrl: 'https://ex.com/a', title: 'Başlık' })?.title).toBe('Başlık');
  });
  it('adres yoksa null', () => {
    expect(parseShared({ text: 'sadece yazı' })).toBeNull();
  });
  it('sharedTitle: adres olan konu başlık sayılmaz', () => {
    expect(sharedTitle('x https://a.com', 'https://a.com')).toBe('x');
  });
});
