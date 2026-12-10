/**
 * Toplu başvuru durum makinesi (saf, birim testli). Sırayla her ilan: CV paketi hazır değilse bekler,
 * hazırsa tarayıcıda doldurulur; form tamam ve otomatik gönderim açıksa motor gönderir, değilse kullanıcıyı bekler.
 * `reports`: sunucuya bildirilecek öğe geçişleri (POST /apply/batches/{id}/items/{job_id}); yalnız
 * filling | needs_user | skipped | failed. submitted bildirilmez: sunucu /applications/observed ile kendisi işaretler.
 */
import type { Batch, BatchItem, ItemState } from './api';

export type Phase = 'preparing' | 'filling' | 'submitting' | 'needs_user' | 'done' | 'stopped';

export type RunState = {
  batchId: string;
  autoSubmit: boolean;
  items: BatchItem[];
  idx: number;
  phase: Phase;
  blockers: string[];
};

export type RunEvent =
  | { t: 'packet'; job_id: string; status: string | null; state?: ItemState }
  /** submitting: tarayıcı motora batch_submit yolladı. Yollamadıysa (manuel kip) kullanıcı bekler. */
  | { t: 'complete'; ok: boolean; blockers: string[]; submitting?: boolean }
  | { t: 'submit_result'; ok: boolean; reason: string | null }
  | { t: 'submitted' }
  | { t: 'next' }
  | { t: 'skip' }
  | { t: 'stop' };

export type Report = { job_id: string; state: ItemState; reason?: string };
export type Step = { state: RunState; reports: Report[] };

const TERMINAL: ReadonlySet<ItemState> = new Set(['submitted', 'skipped', 'failed']);
export const isTerminal = (s: ItemState) => TERMINAL.has(s);

/** Paket hazır mı. Hazırlanamadıysa da form açılır, CV alanını kullanıcı seçer. */
export const packetReady = (status: string | null | undefined) => status === 'ready' || status === 'applied' || status === 'failed';

const setItem = (items: BatchItem[], i: number, patch: Partial<BatchItem>) => items.map((x, k) => (k === i ? { ...x, ...patch } : x));

/** `from` dahil ilk bitmemiş öğeye geçer; yoksa parti biter. */
function enter(s: RunState, from: number, reports: Report[]): Step {
  const i = s.items.findIndex((x, k) => k >= from && !isTerminal(x.state));
  if (i < 0) return { state: { ...s, idx: s.items.length, phase: 'done', blockers: [] }, reports };
  const it = s.items[i];
  if (it.state === 'waiting_ai' || !packetReady(it.packet_status)) {
    return { state: { ...s, idx: i, phase: 'preparing', blockers: [] }, reports };
  }
  return {
    state: { ...s, idx: i, phase: 'filling', blockers: [], items: setItem(s.items, i, { state: 'filling' }) },
    reports: [...reports, { job_id: it.job_id, state: 'filling' }],
  };
}

export function start(b: Batch): Step {
  const s: RunState = { batchId: b.id, autoSubmit: b.auto_submit, items: b.items, idx: 0, phase: 'preparing', blockers: [] };
  if (b.status === 'cancelled') return { state: { ...s, phase: 'stopped' }, reports: [] };
  // current, açık parti yoksa son biten partiyi döner.
  if (b.status === 'done') return { state: { ...s, idx: b.items.length, phase: 'done' }, reports: [] };
  return enter(s, 0, []);
}

const blockerText = (b: string[]) => b.join(' · ');

function finish(s: RunState, state: ItemState, reason?: string): Step {
  const it = s.items[s.idx];
  const next = { ...s, items: setItem(s.items, s.idx, { state, reason: reason ?? null }) };
  const r: Report[] = state === 'submitted' ? [] : [{ job_id: it.job_id, state, ...(reason ? { reason } : {}) }];
  return enter(next, s.idx + 1, r);
}

function needsUser(s: RunState, blockers: string[]): Step {
  const it = s.items[s.idx];
  const reason = blockerText(blockers);
  const same = s.phase === 'needs_user' && blockerText(s.blockers) === reason;
  const state = { ...s, phase: 'needs_user' as const, blockers, items: setItem(s.items, s.idx, { state: 'needs_user', reason: reason || null }) };
  return { state, reports: same ? [] : [{ job_id: it.job_id, state: 'needs_user', ...(reason ? { reason } : {}) }] };
}

export function step(s: RunState, e: RunEvent): Step {
  if (s.phase === 'done' || s.phase === 'stopped') return { state: s, reports: [] };
  const it = s.items[s.idx];
  if (!it) return { state: { ...s, phase: 'done' }, reports: [] };
  switch (e.t) {
    case 'packet': {
      if (e.job_id !== it.job_id) return { state: s, reports: [] };
      const items = setItem(s.items, s.idx, { packet_status: e.status, ...(e.state === 'waiting_ai' ? { state: 'waiting_ai' as const } : {}) });
      const next = { ...s, items };
      if (s.phase !== 'preparing') return { state: next, reports: [] };
      if (e.state === 'waiting_ai' || !packetReady(e.status)) return { state: next, reports: [] };
      return enter({ ...next, items: setItem(items, s.idx, { state: 'ready' }) }, s.idx, []);
    }
    case 'complete':
      if (s.phase === 'submitting' || s.phase === 'preparing') return { state: s, reports: [] };
      if (e.ok && (e.submitting ?? s.autoSubmit)) return { state: { ...s, phase: 'submitting', blockers: [] }, reports: [] };
      return needsUser(s, e.ok ? [] : e.blockers);
    case 'submit_result':
      if (s.phase !== 'submitting') return { state: s, reports: [] };
      // Başarı: submit_observed beklenir (kayıt onunla), o gelince sonraki.
      if (e.ok) return { state: s, reports: [] };
      return needsUser(s, s.blockers.length ? s.blockers : [submitReasonText(e.reason)]);
    case 'submitted':
      return finish(s, 'submitted');
    case 'skip':
      return finish(s, 'skipped');
    case 'next': {
      // Öğe kullanıcıyı bekler halde kalır, sıradakine geçilir.
      const r: Report[] = s.phase === 'needs_user' ? [] : [{ job_id: it.job_id, state: 'needs_user' }];
      return enter({ ...s, items: setItem(s.items, s.idx, { state: 'needs_user' }) }, s.idx + 1, r);
    }
    case 'stop':
      return { state: { ...s, phase: 'stopped' }, reports: [] };
  }
}

const REASONS: Record<string, string> = {
  token: 'Onay geçersiz',
  already_submitted: 'Zaten gönderildi',
  linkedin_easy_apply_only: 'LinkedIn yalnız Easy Apply',
  no_batch: 'Parti yok',
  bad_request: 'Geçersiz istek',
  batch_mismatch: 'Parti uyuşmuyor',
  auto_submit_off: 'Otomatik gönderim kapalı',
  expired: 'Onay süresi doldu',
  changed: 'Sayfa değişti',
  not_final_step: 'Son adım değil',
  incomplete: 'Form eksik',
  not_ready: 'Form hazır değil',
  no_form: 'Form yok',
  no_submit_button: 'Gönder düğmesi bulunamadı',
  ambiguous_submit: 'Birden çok Gönder düğmesi',
  invalid_form: 'Form geçersiz',
};
export function submitReasonText(r: string | null): string {
  return (r && REASONS[r]) || 'Gönderilemedi';
}

/** Motorun zorunlu ön yazı engeli (engine/src/complete.ts). Partide ön yazı peşin üretilmez. */
export const COVER_BLOCKER = 'Ön yazı';

/** Bekleyen öğede "Ön yazı yaz" düğmesi gösterilsin mi. */
export const needsCoverLetter = (s: Pick<RunState, 'phase' | 'blockers'>) => s.phase === 'needs_user' && s.blockers.includes(COVER_BLOCKER);

/** Parti kartı, başlamadan önce: "13 ilan · 13 CV" (ön yazı sayılmaz, peşin üretilmez). */
export const cardLine = (n: number) => `${n} ilan · ${n} CV`;

/** Üst satır: "2/6". */
export const counter = (s: RunState) => `${Math.min(s.idx + 1, s.items.length)}/${s.items.length}`;

/** Bekleyen öğenin tek satırı: engeller ya da kısa yönerge. */
export function needsLine(s: RunState): string {
  return s.blockers.length ? blockerText(s.blockers) : "Gönder'e sen bas";
}

/** "4 gönderildi · 1 atlandı · 1 bekliyor" (sıfırlar yazılmaz, hepsi sıfırsa "0 gönderildi"). */
export function summaryText(items: Pick<BatchItem, 'state'>[]): string {
  const n = (f: (x: ItemState) => boolean) => items.filter((x) => f(x.state)).length;
  const sent = n((x) => x === 'submitted');
  const skipped = n((x) => x === 'skipped');
  const failed = n((x) => x === 'failed');
  const waiting = items.length - sent - skipped - failed;
  const parts = [`${sent} gönderildi`];
  if (skipped) parts.push(`${skipped} atlandı`);
  if (waiting) parts.push(`${waiting} bekliyor`);
  if (failed) parts.push(`${failed} başarısız`);
  return parts.join(' · ');
}

export const STATE_TEXT: Record<ItemState, string> = {
  queued: 'Sırada',
  preparing: 'CV hazırlanıyor',
  ready: 'Hazır',
  filling: 'Dolduruluyor',
  needs_user: 'Seni bekliyor',
  submitted: 'Gönderildi',
  skipped: 'Atlandı',
  failed: 'Başarısız',
  waiting_ai: 'Yapay zeka bekleniyor',
};

/** Bugün ekranındaki ilerleme: "2/6 · GitLab · Dolduruluyor". Açık parti yoksa null. */
export function progressLine(b: Batch | null | undefined, ai = 'Yapay zeka'): string | null {
  // Yalnız running | paused iken.
  if (!b || (b.status !== 'running' && b.status !== 'paused') || !b.items.length) return null;
  const i = b.items.findIndex((x) => !isTerminal(x.state));
  if (i < 0) return null;
  const it = b.items[i];
  const st = it.state === 'waiting_ai' ? `${ai} bekleniyor` : STATE_TEXT[it.state];
  return [`${i + 1}/${b.items.length}`, it.company || it.title || 'İlan', st].join(' · ');
}
