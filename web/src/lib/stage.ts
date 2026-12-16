import type { Application } from '@/api/schemas';

export const STAGE_KEYS = ['applied', 'replied', 'interview', 'offer', 'rejected', 'withdrawn'] as const;
export type Stage = (typeof STAGE_KEYS)[number];

// Backend'deki eşleme tablosunun aynısı (app/platform/applications.py). Sunucu `stage` vermezse kullanılır.
const MAP: [RegExp, Stage][] = [
  [/cevap yok|yanıt yok|yanit yok|no response|no reply|awaiting/, 'applied'],
  [/geri çek|geri cek|withdr|vazgeç|vazgec|iptal|cancel/, 'withdrawn'],
  [/teklif|offer|accepted|kabul|işe alın|ise alin|hired/, 'offer'],
  [/mülakat|mulakat|interview|görüşme|gorusme|case study|teknik test|assessment/, 'interview'],
  [/(^|[^\p{L}])red([^\p{L}]|$)|reddedil|(^|[^\p{L}])ret([^\p{L}]|$)|reject|olumsuz|declin|elendi|not selected|unsuccessful/u, 'rejected'],
  [/cevap|yanıt|yanit|repl|respon|geri dönüş|geri donus/, 'replied'],
];

export function deriveStage(status: string | null | undefined): Stage {
  const s = (status ?? '').replace(/İ/g, 'i').toLowerCase();
  for (const [re, st] of MAP) if (re.test(s)) return st;
  return 'applied';
}

export function stageOf(a: Pick<Application, 'status'> & { stage?: string | null }): Stage {
  return a.stage && (STAGE_KEYS as readonly string[]).includes(a.stage) ? (a.stage as Stage) : deriveStage(a.status);
}

/** Aşamalara göre gruplar; boş gruplar atlanır, sıra STAGE_KEYS düzeninde. Grup içinde yeni tarih önce. */
export function groupByStage<T extends Pick<Application, 'status' | 'applied_at'> & { stage?: string | null }>(rows: T[]) {
  const by = new Map<Stage, T[]>();
  for (const r of rows) {
    const s = stageOf(r);
    by.set(s, [...(by.get(s) ?? []), r]);
  }
  return STAGE_KEYS.filter((k) => by.has(k)).map((k) => ({
    stage: k,
    items: by.get(k)!.slice().sort((a, b) => (b.applied_at || '').localeCompare(a.applied_at || '')),
  }));
}
