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

/** Göreli gün: "bugün", "dün", "3 gün önce", eskiyse tarih. */
export function ago(s: string | null | undefined, now: Date = new Date()): string {
  if (!s) return '';
  const d = new Date(s);
  if (Number.isNaN(d.getTime())) return '';
  const day = (x: Date) => Math.floor(new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime() / 86400000);
  const n = day(now) - day(d);
  if (n <= 0) {
    const h = Math.floor((now.getTime() - d.getTime()) / 3600000);
    if (h >= 1) return `${h} saat önce`;
    const m = Math.floor((now.getTime() - d.getTime()) / 60000);
    return m >= 1 ? `${m} dakika önce` : 'az önce';
  }
  if (n === 1) return 'dün';
  if (n < 7) return `${n} gün önce`;
  return d.toLocaleDateString('tr-TR', { day: 'numeric', month: 'short' });
}

export const isToday = (s: string | null | undefined, now: Date = new Date()) => {
  const d = s ? new Date(s) : null;
  return !!d && !Number.isNaN(d.getTime()) && d.toDateString() === now.toDateString();
};

/** Kaynak ve başvuru kanalı adları için tek eşleme tablosu. */
const SOURCES: Record<string, string> = {
  linkedin: 'LinkedIn',
  linkedin_easy_apply: 'LinkedIn',
  easy_apply: 'LinkedIn',
  email: 'E-posta',
  'e-posta': 'E-posta',
  eposta: 'E-posta',
  mail: 'E-posta',
  teknopark: 'Teknopark',
  indeed: 'Indeed',
  kariyernet: 'Kariyer.net',
  'kariyer.net': 'Kariyer.net',
  kariyer: 'Kariyer.net',
  youthall: 'Youthall',
  secretcv: 'Secretcv',
  remoteok: 'RemoteOK',
  jobgether: 'Jobgether',
  shared: 'Paylaştığın',
  share: 'Paylaştığın',
  manual: 'Elle eklendi',
  form: 'Form',
  web: 'Form',
  ats: 'Form',
};
const PREFIX: [RegExp, string][] = [
  [/^wwr/, 'We Work Remotely'],
  [/^weworkremotely/, 'We Work Remotely'],
  [/^indeed/, 'Indeed'],
  [/^linkedin/, 'LinkedIn'],
  [/^kariyer/, 'Kariyer.net'],
  [/^remoteok/, 'RemoteOK'],
  [/^jobgether/, 'Jobgether'],
  [/teknokent|teknopark|technopark|tekno/, 'Teknokent'],
];
const host = (url?: string | null) => {
  const m = /^https?:\/\/([^/?#:]+)/i.exec(url ?? '');
  return m ? m[1].replace(/^www\./, '') : '';
};
/** Kaynak kodundan sitenin gerçek adı; bilinmiyorsa ilanın alan adı, o da yoksa kod. */
export function sourceName(s: string | null | undefined, url?: string | null): string {
  const k = (s ?? '').trim().toLowerCase();
  if (SOURCES[k]) return SOURCES[k];
  for (const [re, name] of PREFIX) if (re.test(k)) return name;
  return host(url) || s || '';
}

/** Boş olmayan parçaları virgülle birleştirir. */
export const meta = (...parts: (string | null | undefined | false)[]) => parts.filter(Boolean).join(', ');

const JUNK_TITLE = /^(ilanı görüntüle|ilani goruntule|view job|see job|apply|başvur|detaylar?)$/i;

/** Akış kartı için temiz alanlar; boş ya da anlamsız değerler için düzgün düşüş. */
export function cardModel(job: Pick<Job, 'title' | 'company' | 'location' | 'source' | 'url' | 'posted_at' | 'collected_at' | 'ai_eval'>, now: Date = new Date()) {
  const e = evalOf(job);
  const title = (job.title ?? '').trim();
  const company = (job.company ?? '').trim();
  return {
    title: title && !JUNK_TITLE.test(title.toLocaleLowerCase('tr')) ? title : '',
    company,
    location: (job.location ?? '').trim(),
    site: sourceName(job.source, job.url),
    when: ago(job.posted_at || job.collected_at, now),
    score: e.decision ? e.score : null,
    evaluated: !!e.decision,
    why: e.reason || e.reasons[0] || '',
  };
}
