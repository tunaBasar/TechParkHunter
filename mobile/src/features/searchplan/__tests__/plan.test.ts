import { describe, expect, it } from '@jest/globals';
import { SearchPlan } from '@/api/schemas';
import { hasPlan, parseKeywords, planSummary, toInput, validateInput } from '../plan';

describe('arama planı', () => {
  const p = SearchPlan.parse({
    keywords: ['Backend', 'Java', 'Go'],
    places: [{ name: 'İzmir', mode: 'office' }, { name: 'Isparta', mode: 'any' }, { name: 'Türkiye', mode: 'remote' }, { name: '', mode: 'remote' }, { mode: 'weird' }],
    levels: ['entry', 'junior', 'senior'],
    posted_within_days: 7,
    updated_at: '2026-12-09T08:00:00Z',
    source: 'ai',
    stale: true,
  });
  it('kısa hal', () => {
    expect(planSummary(p)).toBe('Aranıyor: Backend, Java, Go. İzmir, Isparta, uzaktan. Yeni mezun ve junior.');
    expect(p.stale).toBe(true);
    expect(p.levels).toEqual(['entry', 'junior']);
  });
  it('boş plan yok sayılır', () => {
    const e = SearchPlan.parse({ keywords: [], places: [], levels: [], posted_within_days: null, updated_at: null, source: null, stale: false });
    expect(hasPlan(e)).toBe(false);
    expect(hasPlan(null)).toBe(false);
    expect(hasPlan(p)).toBe(true);
  });
  it('düzenleme', () => {
    expect(parseKeywords('backend developer,  Java\njava, , go')).toEqual(['backend developer', 'Java', 'go']);
    expect(toInput(null).posted_within_days).toBe(7);
    expect(validateInput({ keywords: [], places: [], levels: [], posted_within_days: 7 })).toMatch(/anahtar kelime/);
    expect(validateInput({ keywords: ['go'], places: [{ name: '', mode: 'remote' }], levels: [], posted_within_days: 7 })).toBeNull();
  });
});
