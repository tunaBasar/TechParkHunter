import { describe, expect, it } from '@jest/globals';
import { plan, type Item } from '../cursor';

const it_ = (id: number, read = false): Item => ({ id, title: `T${id}`, body: `B${id}`, url: `/ilan/${id}`, read_at: read ? 'x' : null });

describe('bildirim imleci', () => {
  it('ilk kurulumda eskiler öttürülmez, imleç en yeniye', () => {
    expect(plan([it_(3), it_(2)], null)).toEqual({ kind: 'none', advanceTo: 3 });
  });
  it('tek yeni öğe -> tekil bildirim, imleç o id', () => {
    const p = plan([it_(5), it_(4)], 4);
    expect(p.kind).toBe('single');
    expect(p.advanceTo).toBe(5);
  });
  it('arka plandan dönüş: birden çok kaçan öğe -> tek özet', () => {
    const p = plan([it_(9), it_(8), it_(7, true), it_(6), it_(5)], 5);
    expect(p).toMatchObject({ kind: 'summary', count: 3, title: '3 yeni bildirim', url: '/bildirimler', advanceTo: 9 });
  });
  it('gösterimden sonra (imleç ilerledi) tekrar gösterim yok', () => {
    const list = [it_(9), it_(8)];
    const first = plan(list, 7);
    expect(first.kind).toBe('summary');
    expect(plan(list, first.advanceTo)).toEqual({ kind: 'none', advanceTo: null });
  });
  it('gösterim başarısızsa imleç ilerlemez: sonraki yoklamada yine gösterilir', () => {
    const list = [it_(9)];
    expect(plan(list, 8).kind).toBe('single'); // çağıran ok=false ise kaydetmez
    expect(plan(list, 8).kind).toBe('single');
  });
  it('liste ekranı açıkken ya da FCM kayıtlıyken gösterim yok, imleç ilerler', () => {
    expect(plan([it_(9), it_(8)], 5, { viewing: true })).toEqual({ kind: 'none', advanceTo: 9 });
    expect(plan([it_(9)], 5, { fcm: true })).toEqual({ kind: 'none', advanceTo: 9 });
  });
  it('okunmuş ya da eski öğeler sayılmaz; string id', () => {
    expect(plan([it_(9, true), it_(3)], 5)).toEqual({ kind: 'none', advanceTo: null });
    expect(plan([{ ...it_(0), id: '12' }], 10).advanceTo).toBe(12);
  });
});
