import { describe, expect, it } from '@jest/globals';
import { backoffMs, closeInfo, decodeText, diffInput, diffText, encode, jpegSize, SENTINEL, toBase64 } from '../protocol';

describe('encode', () => {
  it('tap 0-1 aralığına kırpılır', () => {
    expect(JSON.parse(encode({ type: 'tap', x: 1.5, y: -0.2 })!)).toEqual({ type: 'tap', x: 1, y: 0 });
    expect(encode({ type: 'tap', x: NaN, y: 0 })).toBeNull();
  });
  it('scroll tamsayı ve ±3000', () => {
    expect(JSON.parse(encode({ type: 'scroll', dy: 9999.4 })!)).toEqual({ type: 'scroll', dy: 3000 });
    expect(encode({ type: 'scroll', dy: 0.2 })).toBeNull();
  });
  it('metin 5000 karakter, boş gönderilmez', () => {
    expect(JSON.parse(encode({ type: 'text', value: 'a'.repeat(6000) })!).value).toHaveLength(5000);
    expect(encode({ type: 'text', value: '' })).toBeNull();
  });
  it('tuş', () => expect(encode({ type: 'key', key: 'Enter' })).toBe('{"type":"key","key":"Enter"}'));
});

describe('decodeText / closeInfo / backoff', () => {
  it('durum mesajı', () => {
    expect(decodeText('{"type":"state","state":"applied","reason":null}')).toEqual({ state: 'applied', reason: '' });
    expect(decodeText('{"type":"x"}')).toBeNull();
    expect(decodeText('bozuk')).toBeNull();
  });
  it('kapanış kodları', () => {
    expect(closeInfo(4401).retry).toBe(false);
    expect(closeInfo(4404).retry).toBe(false);
    expect(closeInfo(1006).retry).toBe(true);
  });
  it('üstel bekleme tavanlı', () => {
    const r = () => 0.5;
    expect([0, 1, 2, 3, 10].map((a) => backoffMs(a, r))).toEqual([500, 1000, 2000, 4000, 15000]);
  });
});

describe('gizli girdi farkı', () => {
  it('yazma ve silme', () => {
    expect(diffInput(SENTINEL + 'ab')).toEqual({ backspaces: 0, text: 'ab' });
    expect(diffInput('')).toEqual({ backspaces: 1, text: '' });
  });
});

describe('ikili', () => {
  it('base64 Buffer ile aynı', () => {
    for (const n of [0, 1, 2, 3, 4, 5, 100, 30000]) {
      const b = new Uint8Array(n).map((_, i) => (i * 37 + 11) & 255);
      expect(toBase64(b)).toBe(Buffer.from(b).toString('base64'));
    }
  });
  it('JPEG SOF boyutu', () => {
    const b = new Uint8Array([0xff, 0xd8, 0xff, 0xe0, 0, 4, 0, 0, 0xff, 0xc0, 0, 17, 8, 0x03, 0x84, 0x05, 0x00, 3, 0, 0, 0, 0, 0, 0]);
    expect(jpegSize(b)).toEqual({ width: 1280, height: 900 });
    expect(jpegSize(new Uint8Array([1, 2, 3]))).toBeNull();
  });
});

describe('diffText (hızlı yazım)', () => {
  it('önceki metne göre yalnız eklenen gider; birleşen tuşlar çoğalmaz', () => {
    expect(diffText(SENTINEL, SENTINEL + 'B')).toEqual({ backspaces: 0, text: 'B' });
    expect(diffText(SENTINEL + 'B', SENTINEL + 'Basar')).toEqual({ backspaces: 0, text: 'asar' });
  });
  it('silme ve IME yeniden yazımı', () => {
    expect(diffText(SENTINEL + 'abc', SENTINEL + 'ab')).toEqual({ backspaces: 1, text: '' });
    expect(diffText(SENTINEL, '')).toEqual({ backspaces: 1, text: '' });
    expect(diffText(SENTINEL + 'teh', SENTINEL + 'the')).toEqual({ backspaces: 2, text: 'he' });
    expect(diffText(SENTINEL + 'ş', SENTINEL + 'şğ')).toEqual({ backspaces: 0, text: 'ğ' });
  });
});
