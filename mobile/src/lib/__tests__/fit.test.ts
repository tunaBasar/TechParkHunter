import { describe, expect, it } from '@jest/globals';
import { Job } from '@/api/schemas';
import { cardModel, evalOf, fitSort, fitSummary, isOutdated, signed } from '@/lib/format';

const job = (id: string, ai_eval: Record<string, unknown> | null, extra: Record<string, unknown> = {}) => Job.parse({ id, ai_eval, ...extra });
const v2 = (score: number, breakdown: unknown[] = [], extra: Record<string, unknown> = {}) => ({ score, decision: 'apply', score_version: 2, base: 50, breakdown, notes: ['Ankara, ofisten'], ...extra });

describe('uyum puanı', () => {
  it('v2 dökümü okur, eski kayıt düşer', () => {
    const e = evalOf(job('a', v2(62, [{ points: 12, kind: 'skill', text: 'Java, Spring' }, { points: -8, kind: 'experience', text: '3 yıl deneyim' }, { points: 0, kind: 'other', text: 'x' }])));
    expect(e.version).toBe(2);
    expect(e.breakdown).toHaveLength(2);
    expect(e.notes).toEqual(['Ankara, ofisten']);
    const old = evalOf(job('b', { score: 70, decision: 'apply', reason: 'iyi' }));
    expect(old.breakdown).toEqual([]);
    expect(old.version).toBeNull();
    expect(isOutdated(job('b', { score: 70, decision: 'apply' }))).toBe(true);
    expect(isOutdated(job('c', { score: 0, decision: 'skip', by: 'prefilter' }))).toBe(false);
    expect(isOutdated(job('d', null))).toBe(false);
  });
  it('kart özeti en büyük artı ve eksi', () => {
    const items = [
      { points: 5, kind: 'skill', text: 'Docker' },
      { points: 12, kind: 'skill', text: 'Java, Spring' },
      { points: -3, kind: 'language', text: 'Almanca' },
      { points: -8, kind: 'experience', text: '3 yıl deneyim' },
    ];
    expect(fitSummary(items)).toBe('+12 Java, Spring  \u22128 3 yıl deneyim');
    expect(fitSummary([])).toBeNull();
    expect(signed(-4)).toBe('\u22124');
    expect(cardModel(job('x', { score: 60, decision: 'maybe', reason: 'eski' })).why).toBe('eski');
    expect(cardModel(job('y', v2(62, items))).why).toBe('+12 Java, Spring  \u22128 3 yıl deneyim');
    const pre = cardModel(job('z', { score: 0, decision: 'skip', by: 'prefilter', reason: 'Staj ilanı' }));
    expect(pre.prefilter).toBe(true);
  });
  it('sıra: puan azalan, değerlendirilmemiş, ön süzgeç en sonda', () => {
    const list = [
      job('pre', { score: 0, decision: 'skip', by: 'prefilter' }),
      job('none1', null, { ats_score: 10, collected_at: '2026-12-01' }),
      job('low', { score: 30, decision: 'skip' }),
      job('none2', null, { ats_score: 40 }),
      job('high', v2(80)),
      job('mid', v2(55)),
    ];
    expect(fitSort(list).map((j) => j.id)).toEqual(['high', 'mid', 'low', 'none2', 'none1', 'pre']);
  });
});
