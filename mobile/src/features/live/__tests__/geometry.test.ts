import { describe, expect, it } from '@jest/globals';
import { clampZoom, dragToScroll, fitRect, mapTap, tapTarget, unzoom } from '../geometry';

const frame = { width: 1280, height: 900 };

describe('fitRect', () => {
  it('dikey ekranda üst/alt letterbox', () => {
    const r = fitRect({ width: 400, height: 700 }, frame);
    expect(r.scale).toBeCloseTo(400 / 1280);
    expect(r.x).toBe(0);
    expect(r.height).toBeCloseTo(281.25);
    expect(r.y).toBeCloseTo((700 - 281.25) / 2);
  });
  it('yatay ekranda sol/sağ letterbox', () => {
    const r = fitRect({ width: 2000, height: 900 }, frame);
    expect(r.scale).toBe(1);
    expect(r.x).toBe(360);
    expect(r.y).toBe(0);
  });
  it('sıfır boyut', () => expect(fitRect({ width: 0, height: 10 }, frame).width).toBe(0));
});

describe('mapTap', () => {
  const stage = { width: 400, height: 700 };
  const r = fitRect(stage, frame);
  it('köşeler ve merkez', () => {
    expect(mapTap(0, r.y, stage, frame)).toEqual({ x: 0, y: 0 });
    expect(mapTap(400, r.y + r.height, stage, frame)).toEqual({ x: 1, y: 1 });
    expect(mapTap(200, 350, stage, frame)).toEqual({ x: 0.5, y: 0.5 });
  });
  it('letterbox payına dokunma yok sayılır', () => {
    expect(mapTap(200, 10, stage, frame)).toBeNull();
    expect(mapTap(200, 690, stage, frame)).toBeNull();
  });
  it('yakınlaştırma: 2x merkezde, merkez aynı kalır', () => {
    expect(mapTap(200, 350, stage, frame, { scale: 2, tx: 0, ty: 0 })).toEqual({ x: 0.5, y: 0.5 });
    // ekranın sol kenarı 2x'te görüntünün %25'ine denk gelir
    expect(mapTap(0, 350, stage, frame, { scale: 2, tx: 0, ty: 0 })!.x).toBeCloseTo(0.25);
  });
  it('yakınlaştırma + öteleme', () => {
    // 2x, sağa 200 px kaydırılmış: ekran merkezi görüntünün %25'i
    expect(mapTap(200, 350, stage, frame, { scale: 2, tx: 200, ty: 0 })!.x).toBeCloseTo(0.25);
  });
  it('unzoom tersini alır', () => {
    const z = { scale: 3, tx: -40, ty: 25 };
    const p = unzoom(123, 456, stage, z);
    // ileri dönüşüm: c + t + s*(p - c)
    expect(200 + z.tx + z.scale * (p.x - 200)).toBeCloseTo(123);
    expect(350 + z.ty + z.scale * (p.y - 350)).toBeCloseTo(456);
  });
});

describe('dragToScroll / clampZoom', () => {
  const stage = { width: 640, height: 900 };
  it('parmak yukarı = aşağı kaydır, CSS px ölçekli', () => {
    expect(dragToScroll(-50, stage, frame)).toBe(100); // ölçek 0.5
    expect(dragToScroll(50, stage, frame, { scale: 2, tx: 0, ty: 0 })).toBe(-50);
  });
  it('yakınlaştırma 1-4 kat ve kenar sınırı', () => {
    expect(clampZoom({ scale: 0.5, tx: 30, ty: 30 }, stage)).toEqual({ scale: 1, tx: 0, ty: 0 });
    const z = clampZoom({ scale: 9, tx: 5000, ty: -5000 }, stage);
    expect(z).toEqual({ scale: 4, tx: 960, ty: -1350 });
  });
});

describe('tapTarget (güncel ölçülerle dokunma eşleme)', () => {
  // Gerçek cihaz: 1080x2400 px @2.625 -> ~411x914 dp; sahne başlık/araç çubuğu çıkınca ~411x583.
  const stage = { width: 411.43, height: 583 };
  it('ölçülmemiş sahne ve bilinmeyen kare nedenli döner (sessiz null yok)', () => {
    expect(tapTarget(10, 10, { width: 0, height: 0 }, frame)).toEqual({ ok: false, reason: 'stage-unmeasured' });
    expect(tapTarget(10, 10, stage, { width: 0, height: 0 })).toEqual({ ok: false, reason: 'frame-unknown' });
  });
  it('letterbox payı', () => {
    expect(tapTarget(200, 5, stage, frame)).toEqual({ ok: false, reason: 'letterbox' });
  });
  it('güncel sahne ölçüsüyle doğru oransal nokta; ilk render ölçüsü (0x0) kullanılmaz', () => {
    const r = fitRect(stage, frame);
    // sayfadaki first_name alanı (CSS 183,90) ekrandaki karşılığına dokunma
    const px = r.x + (183 / 1280) * r.width;
    const py = r.y + (90 / 900) * r.height;
    const t = tapTarget(px, py, stage, frame);
    expect(t.ok).toBe(true);
    if (t.ok) {
      expect(t.x * 1280).toBeCloseTo(183, 0);
      expect(t.y * 900).toBeCloseTo(90, 0);
    }
  });
  it('yakınlaştırılmış sahnede de eşler', () => {
    const t = tapTarget(stage.width / 2, stage.height / 2, stage, frame, { scale: 3, tx: 0, ty: 0 });
    expect(t).toEqual({ ok: true, x: 0.5, y: 0.5 });
  });
});
