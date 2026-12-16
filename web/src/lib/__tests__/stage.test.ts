import { describe, expect, it } from '@jest/globals';
import { deriveStage, groupByStage, stageOf } from '../stage';

describe('aşama', () => {
  it('serbest metinden türetir', () => {
    expect(deriveStage('gönderildi')).toBe('applied');
    expect(deriveStage('Mülakat')).toBe('interview');
    expect(deriveStage('reddedildi')).toBe('rejected');
    expect(deriveStage('ret')).toBe('rejected');
    expect(deriveStage('cevap yok')).toBe('applied');
    expect(deriveStage('yanıt geldi')).toBe('replied');
    expect(deriveStage('Teklif')).toBe('offer');
    expect(deriveStage('geri çekildi')).toBe('withdrawn');
    expect(deriveStage('')).toBe('applied');
    expect(deriveStage('kredi')).toBe('applied');
  });
  it('sunucu aşaması varsa onu kullanır, geçersizse türetir', () => {
    expect(stageOf({ status: 'gönderildi', stage: 'offer' })).toBe('offer');
    expect(stageOf({ status: 'interview', stage: 'bilinmez' })).toBe('interview');
    expect(stageOf({ status: 'interview' })).toBe('interview');
  });
  it('gruplar sırayla ve tarih yeniden eskiye', () => {
    const g = groupByStage([
      { status: 'gönderildi', applied_at: '2026-01-01' },
      { status: 'interview', applied_at: '2026-01-03' },
      { status: 'gönderildi', applied_at: '2026-01-05' },
    ]);
    expect(g.map((x) => x.stage)).toEqual(['applied', 'interview']);
    expect(g[0].items[0].applied_at).toBe('2026-01-05');
  });
});

import { ago, meta, sourceName } from '../format';
describe('biçim', () => {
  const now = new Date(2026, 11, 9, 12);
  it('göreli gün', () => {
    expect(ago(new Date(2026, 11, 9, 10).toISOString(), now)).toBe('2 saat önce');
    expect(ago(new Date(2026, 11, 9, 11, 50).toISOString(), now)).toBe('10 dakika önce');
    expect(ago(new Date(2026, 11, 8, 23).toISOString(), now)).toBe('dün');
    expect(ago(new Date(2026, 11, 5).toISOString(), now)).toBe('4 gün önce');
    expect(ago('', now)).toBe('');
  });
  it('meta ve kaynak adı', () => {
    expect(meta('A', '', null, 'B')).toBe('A, B');
    expect(sourceName('kariyernet')).toBe('Kariyer.net');
    expect(sourceName('xyz')).toBe('xyz');
    expect(sourceName('wwr_fullstack')).toBe('We Work Remotely');
    expect(sourceName('wwr_backend')).toBe('We Work Remotely');
    expect(sourceName('indeed_phone')).toBe('Indeed');
    expect(sourceName('remoteok')).toBe('RemoteOK');
    expect(sourceName('shared')).toBe('Paylaştığın');
    expect(sourceName('secretcv')).toBe('Secretcv');
    expect(sourceName('odtu_teknokent')).toBe('Teknokent');
    expect(sourceName('bilinmez', 'https://www.acme.io/jobs/1')).toBe('acme.io');
  });
});

import { aiName, summaryLines } from '../ai';
describe('yapay zeka özeti', () => {
  const base = { date: '', provider: { label: 'Claude', ok: true }, evaluated: 9, recommended: 2, packets_ready: 2, packets_generating: 0, applied: 0, pending_approvals: 0, last_collect_at: null, items: [] };
  it('ad sağlayıcı etiketinden', () => {
    expect(aiName(base as never)).toBe('Claude');
    expect(aiName(null, [{ label: '' }, { label: 'GPT iş' }])).toBe('GPT iş');
    expect(aiName(null, [])).toBe('Yapay zeka');
  });
  it('cümleler', () => {
    expect(summaryLines(base as never, 'Claude')).toEqual({ title: '2 uygun ilan', detail: 'Bugün 9 ilan puanlandı, 2 CV hazır' });
    expect(summaryLines({ ...base, recommended: 0 } as never).title).toBe('Uygun ilan yok');
    expect(summaryLines({ ...base, evaluated: 0, packets_ready: 0 } as never, 'Claude').title).toBe('Bugün puanlanan ilan yok');
  });
});

import { cardModel } from '../format';
describe('akış kartı', () => {
  const now = new Date(2026, 11, 9, 12);
  const base = { title: 'Backend Developer', company: 'Acme', location: 'Ankara', source: 'wwr_backend', url: 'https://weworkremotely.com/x', posted_at: '', collected_at: new Date(2026, 11, 8, 9).toISOString(), ai_eval: { score: 81, decision: 'apply', reason: 'Python ve uzaktan' } };
  it('site adı, göreli tarih, yapay zeka puanı ve gerekçe', () => {
    expect(cardModel(base as never, now)).toMatchObject({ site: 'We Work Remotely', when: 'dün', score: 81, evaluated: true, why: 'Python ve uzaktan' });
  });
  it('değerlendirilmemişse puan yok, ATS puanı kullanılmaz', () => {
    expect(cardModel({ ...base, ai_eval: {} } as never, now)).toMatchObject({ score: null, evaluated: false });
  });
  it('boş ya da anlamsız başlık ve şirket düşer', () => {
    const m = cardModel({ ...base, title: 'İlanı görüntüle', company: '  ', source: 'indeed_phone' } as never, now);
    expect(m).toMatchObject({ title: '', company: '', site: 'Indeed' });
  });
});
