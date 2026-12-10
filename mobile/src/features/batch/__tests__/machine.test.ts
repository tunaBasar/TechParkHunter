import { BatchItem, Batch } from '../api';
import { counter, needsLine, progressLine, start, step, submitReasonText, summaryText, type RunEvent, type RunState, type Step } from '../machine';

const item = (job_id: string, over: Record<string, unknown> = {}) => BatchItem.parse({ job_id, title: `İlan ${job_id}`, company: `Firma ${job_id}`, state: 'queued', packet_status: 'ready', ...over });
const batch = (items: ReturnType<typeof item>[], over: Record<string, unknown> = {}) => Batch.parse({ id: 'b1', status: 'running', auto_submit: false, items, ...over });

const run = (s: RunState, ...evs: RunEvent[]): Step => {
  let r: Step = { state: s, reports: [] };
  const all: Step['reports'] = [];
  for (const e of evs) {
    r = step(r.state, e);
    all.push(...r.reports);
  }
  return { state: r.state, reports: all };
};

describe('toplu başvuru durum makinesi', () => {
  it('paket hazırsa ilk ilan dolumla başlar ve sunucuya filling bildirilir', () => {
    const r = start(batch([item('1'), item('2')]));
    expect(r.state.phase).toBe('filling');
    expect(r.state.idx).toBe(0);
    expect(r.reports).toEqual([{ job_id: '1', state: 'filling' }]);
    expect(counter(r.state)).toBe('1/2');
  });

  it('paket hazır değilse bekler, hazır olunca dolar', () => {
    let r = start(batch([item('1', { packet_status: 'generating' })]));
    expect(r.state.phase).toBe('preparing');
    expect(r.reports).toEqual([]);
    r = step(r.state, { t: 'packet', job_id: '1', status: 'generating' });
    expect(r.state.phase).toBe('preparing');
    r = step(r.state, { t: 'packet', job_id: '1', status: 'ready' });
    expect(r.state.phase).toBe('filling');
    expect(r.reports).toEqual([{ job_id: '1', state: 'filling' }]);
  });

  it('waiting_ai iken hazırlıkta kalır', () => {
    const r = start(batch([item('1', { state: 'waiting_ai', packet_status: null })]));
    expect(r.state.phase).toBe('preparing');
    expect(step(r.state, { t: 'packet', job_id: '1', status: null, state: 'waiting_ai' }).state.phase).toBe('preparing');
  });

  it('başka ilanın paket haberi yok sayılır', () => {
    const r = start(batch([item('1', { packet_status: 'generating' }), item('2')]));
    expect(step(r.state, { t: 'packet', job_id: '2', status: 'ready' }).state.phase).toBe('preparing');
  });

  it('otomatik açık ve form tamam: gönderiliyor, başarı sonrası sonraki ilan', () => {
    const s = start(batch([item('1'), item('2')], { auto_submit: true })).state;
    let r = step(s, { t: 'complete', ok: true, blockers: [] });
    expect(r.state.phase).toBe('submitting');
    r = step(r.state, { t: 'submit_result', ok: true, reason: null });
    expect(r.state.phase).toBe('submitting');
    expect(r.reports).toEqual([]);
    r = step(r.state, { t: 'submitted' });
    expect(r.reports).toEqual([{ job_id: '2', state: 'filling' }]);
    expect(r.state.idx).toBe(1);
    expect(r.state.phase).toBe('filling');
  });

  it('otomatik açık ama gönderim reddedildi: needs_user', () => {
    const s = start(batch([item('1')], { auto_submit: true })).state;
    const r = run(s, { t: 'complete', ok: true, blockers: [] }, { t: 'submit_result', ok: false, reason: 'not_final_step' });
    expect(r.state.phase).toBe('needs_user');
    expect(needsLine(r.state)).toBe('Son adım değil');
    expect(r.reports).toEqual([{ job_id: '1', state: 'needs_user', reason: 'Son adım değil' }]);
  });

  it('bilinmeyen neden kısa genel metin', () => {
    expect(submitReasonText('yeni_neden')).toBe('Gönderilemedi');
    expect(submitReasonText('no_submit_button')).toBe('Gönder düğmesi bulunamadı');
    expect(submitReasonText('changed')).toBe('Sayfa değişti');
  });

  it('otomatik açık ama batch_submit gitmedi (fill-context.batch/token yok): kullanıcı bekler', () => {
    const s = start(batch([item('1')], { auto_submit: true })).state;
    expect(step(s, { t: 'complete', ok: true, blockers: [], submitting: false }).state.phase).toBe('needs_user');
  });

  it('otomatik kapalı: form tamam olsa da kullanıcı bekler', () => {
    const s = start(batch([item('1')])).state;
    const r = step(s, { t: 'complete', ok: true, blockers: [] });
    expect(r.state.phase).toBe('needs_user');
    expect(needsLine(r.state)).toBe("Gönder'e sen bas");
    expect(r.reports).toEqual([{ job_id: '1', state: 'needs_user' }]);
  });

  it('form eksik: engeller tek satır, aynı engeller tekrar bildirilmez', () => {
    const s = start(batch([item('1')], { auto_submit: true })).state;
    let r = step(s, { t: 'complete', ok: false, blockers: ['Ülke', 'KVKK onayı'] });
    expect(r.state.phase).toBe('needs_user');
    expect(needsLine(r.state)).toBe('Ülke · KVKK onayı');
    expect(r.reports).toEqual([{ job_id: '1', state: 'needs_user', reason: 'Ülke · KVKK onayı' }]);
    r = step(r.state, { t: 'complete', ok: false, blockers: ['Ülke', 'KVKK onayı'] });
    expect(r.reports).toEqual([]);
  });

  it('needs_user iken kullanıcı tamamlayınca (CV geldi) otomatik gönderime geçer', () => {
    const s = start(batch([item('1')], { auto_submit: true })).state;
    const r = run(s, { t: 'complete', ok: false, blockers: ['CV'] }, { t: 'complete', ok: true, blockers: [] });
    expect(r.state.phase).toBe('submitting');
  });

  it('kullanıcı Gönder\'e basınca (submit_observed) sonraki ilana geçer', () => {
    const s = start(batch([item('1'), item('2')])).state;
    const r = run(s, { t: 'complete', ok: false, blockers: ['Ülke'] }, { t: 'submitted' });
    expect(r.state.items[0].state).toBe('submitted');
    expect(r.state.idx).toBe(1);
  });

  it('Atla öğeyi atlar, Sonraki bekler halde bırakır', () => {
    const s = start(batch([item('1'), item('2'), item('3')])).state;
    let r = step(s, { t: 'skip' });
    expect(r.reports[0]).toEqual({ job_id: '1', state: 'skipped' });
    r = step(r.state, { t: 'next' });
    expect(r.reports[0]).toEqual({ job_id: '2', state: 'needs_user' });
    expect(r.state.items[1].state).toBe('needs_user');
    expect(r.state.idx).toBe(2);
  });

  it('Durdur: sonraki olaylar yok sayılır', () => {
    const s = start(batch([item('1'), item('2')])).state;
    const r = run(s, { t: 'stop' }, { t: 'submitted' }, { t: 'skip' });
    expect(r.state.phase).toBe('stopped');
    expect(r.reports).toEqual([]);
  });

  it('submitted sunucuya items ile bildirilmez (observed ile işaretlenir)', () => {
    const s = start(batch([item('1')])).state;
    const r = step(s, { t: 'submitted' });
    expect(r.reports).toEqual([]);
    expect(r.state.items[0].state).toBe('submitted');
  });

  it('son biten parti (done) özetle açılır', () => {
    expect(start(batch([item('1')], { status: 'done' })).state.phase).toBe('done');
  });

  it('iptal edilmiş parti durmuş başlar', () => {
    expect(start(batch([item('1')], { status: 'cancelled' })).state.phase).toBe('stopped');
  });

  it('son: bitmiş öğeler atlanır, hepsi bitince özet', () => {
    const s = start(batch([item('1', { state: 'submitted' }), item('2'), item('3'), item('4')])).state;
    expect(s.idx).toBe(1);
    const r = run(s, { t: 'submitted' }, { t: 'skip' }, { t: 'next' });
    expect(r.state.phase).toBe('done');
    expect(summaryText(r.state.items)).toBe('2 gönderildi · 1 atlandı · 1 bekliyor');
  });

  it('boş parti hemen biter', () => {
    expect(start(batch([])).state.phase).toBe('done');
    expect(summaryText([])).toBe('0 gönderildi');
  });
});

describe('ilerleme satırı', () => {
  it('"2/6 · GitLab · Dolduruluyor"', () => {
    const items = [item('1', { state: 'submitted' }), item('2', { company: 'GitLab', state: 'filling' }), item('3'), item('4'), item('5'), item('6')];
    expect(progressLine(batch(items))).toBe('2/6 · GitLab · Dolduruluyor');
  });
  it('açık parti yoksa ya da bittiyse null', () => {
    expect(progressLine(null)).toBeNull();
    expect(progressLine(batch([item('1', { state: 'submitted' })]))).toBeNull();
    expect(progressLine(batch([item('1')], { status: 'done' }))).toBeNull();
    expect(progressLine(batch([item('1')], { status: 'cancelled' }))).toBeNull();
    expect(progressLine(batch([item('1')], { status: 'paused' }))).toBe('1/1 · Firma 1 · Sırada');
  });
  it('yapay zeka bekleniyorsa sağlayıcı adı', () => {
    expect(progressLine(batch([item('1', { company: 'Acme', state: 'waiting_ai' })]), 'Claude')).toBe('1/1 · Acme · Claude bekleniyor');
  });
});
