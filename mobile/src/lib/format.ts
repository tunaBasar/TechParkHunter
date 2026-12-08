import type { Job } from '@/api/schemas';

/** Yapay zeka değerlendirmesi alan adlarını normalleştirir (eski Türkçe anahtarlar dahil). */
export function evalOf(job: Pick<Job, 'ai_eval'>) {
  const e = (job.ai_eval ?? {}) as Record<string, unknown>;
  const decision = (e.decision ?? e.karar ?? null) as string | null;
  const score = (e.score ?? e.puan ?? null) as number | null;
  const list = (v: unknown) => (Array.isArray(v) ? v.filter((x) => typeof x === 'string') as string[] : []);
  return {
    decision: decision && ['apply', 'maybe', 'skip'].includes(decision) ? (decision as 'apply' | 'maybe' | 'skip') : null,
    score: typeof score === 'number' ? Math.round(score) : null,
    reason: String(e.reason ?? e.rationale ?? e.gerekce ?? ''),
    reasons: list(e.reasons),
    risks: list(e.risks ?? e.riskler),
    evaluatedAt: typeof e.evaluated_at === 'string' ? e.evaluated_at : '',
  };
}

/**
 * ATS bilgisi. GET /jobs listesi özet biçim (`ats.score`, `signals`, `matched`) döner;
 * GET /jobs/{id} ham biçim (`ats.tailored.{score, signals, matched_labels}`) döner. İkisini de okur.
 */
export function atsOf(job: Pick<Job, 'ats' | 'ats_score'>) {
  const a = (job.ats ?? {}) as Record<string, unknown>;
  const t = (a.tailored && typeof a.tailored === 'object' ? a.tailored : a) as Record<string, unknown>;
  const list = (...vs: unknown[]) => {
    for (const v of vs) if (Array.isArray(v)) return v.filter((x) => typeof x === 'string') as string[];
    return [];
  };
  const score = typeof t.score === 'number' ? t.score : typeof a.score === 'number' ? a.score : job.ats_score;
  return {
    score: typeof score === 'number' ? Math.round(score) : null,
    signals: list(t.signals, a.signals, t.knockouts),
    flags: list(t.flags, a.flags),
    matched: list(t.matched_labels, a.matched, a.matched_labels),
    missing: list(t.missing_entirely_labels, a.missing, a.missing_entirely_labels),
  };
}

export function fmtDate(s: string | null | undefined): string {
  if (!s) return '';
  const d = new Date(s);
  if (Number.isNaN(d.getTime())) return s;
  return d.toLocaleDateString('tr-TR', { day: 'numeric', month: 'short', year: 'numeric' });
}

export function fmtDateTime(s: string | number | null | undefined): string {
  if (s == null || s === '') return '';
  const d = typeof s === 'number' ? new Date(s < 1e12 ? s * 1000 : s) : new Date(s);
  if (Number.isNaN(d.getTime())) return String(s);
  return d.toLocaleString('tr-TR', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
}

export const fmtSize = (n: number) => (n > 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);

export const errMsg = (e: unknown) => (e instanceof Error ? e.message : 'Bir şeyler ters gitti.');

/** "08:30" biçimi. */
export const isTime = (s: string) => /^([01]\d|2[0-3]):[0-5]\d$/.test(s);
