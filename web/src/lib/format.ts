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
    prefilter: e.by === 'prefilter',
    version: typeof e.score_version === 'number' ? e.score_version : null,
    base: typeof e.base === 'number' ? e.base : 50,
    breakdown: breakdownOf(e.breakdown),
    notes: list(e.notes),
    /** Konum/izin şartı karşılanmıyorsa Türkçe gerekçe (sunucu puanı 15'e indirir). */
    gate: typeof e.gate_reason === 'string' ? e.gate_reason : '',
  };
}

export type FitItem = { points: number; kind: string; text: string };

function breakdownOf(v: unknown): FitItem[] {
  if (!Array.isArray(v)) return [];
  return v
    .filter((x): x is Record<string, unknown> => !!x && typeof x === 'object' && typeof (x as { points?: unknown }).points === 'number')
    .map((x) => ({ points: Math.round(x.points as number), kind: String(x.kind ?? 'other'), text: String(x.text ?? '').trim() }))
    .filter((x) => x.points !== 0 && x.text);
}

/** Puan eski yöntemle mi verildi: AI kararı var, ön süzgeç değil, score_version yok. */
export function isOutdated(job: Pick<Job, 'ai_eval'>): boolean {
  const e = evalOf(job);
  return !!e.decision && !e.prefilter && e.version == null;
}

/** "+12" / "−8" (gerçek eksi işareti). */
export const signed = (n: number) => (n > 0 ? `+${n}` : `\u2212${Math.abs(n)}`);

/** Kart özeti: en büyük artı ve en büyük eksi kalem. Döküm yoksa null. */
export function fitSummary(items: FitItem[]): string | null {
  if (!items.length) return null;
  const plus = items.filter((x) => x.points > 0).sort((a, b) => b.points - a.points)[0];
  const minus = items.filter((x) => x.points < 0).sort((a, b) => a.points - b.points)[0];
  return [plus, minus].filter(Boolean).map((x) => `${signed(x!.points)} ${x!.text}`).join('  ') || null;
}

/** Bugün sıralaması: puanlılar azalan, sonra değerlendirilmemişler (ATS, tarih), en sonda ön süzgeç elenenleri. */
export function fitSort<T extends Pick<Job, 'ai_eval' | 'ats_score' | 'collected_at'>>(jobs: T[]): T[] {
  const tier = (j: T) => {
    const e = evalOf(j);
    if (e.prefilter) return 2;
    return e.decision && e.score != null ? 0 : 1;
  };
  return jobs
    .map((j, i) => ({ j, i, t: tier(j), s: evalOf(j).score ?? -1 }))
    .sort((a, b) => {
      if (a.t !== b.t) return a.t - b.t;
      if (a.t === 0 && a.s !== b.s) return b.s - a.s;
      if (a.t === 1) {
        const d = (b.j.ats_score ?? -1) - (a.j.ats_score ?? -1);
        if (d) return d;
        const c = (b.j.collected_at || '').localeCompare(a.j.collected_at || '');
        if (c) return c;
      }
      return a.i - b.i;
    })
    .map((x) => x.j);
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
  const obj = (v: unknown) => (v && typeof v === 'object' && !Array.isArray(v) ? (v as Record<string, unknown>) : null);
  const n = (v: unknown) => (typeof v === 'number' && Number.isFinite(v) ? Math.round(v) : null);
  const base = obj(a.base);
  const pot = obj(a.potential);
  const pk = obj(a.packet);
  const baseScore = n(base?.score);
  const potScore = n(pot?.score);
  const packetScore = n(pk?.score);
  const addable = list(pot?.addable_labels);
  const packetAdded = list(pk?.added_labels);
  return {
    baseScore,
    potentialScore: potScore != null && baseScore != null && potScore > baseScore ? potScore : null,
    addable,
    packetScore,
    packetAdded,
    stillMissing: list(pk?.still_missing),
    aiCalls: n(pk?.ai_calls),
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
  techcareer: 'Techcareer',
  toptalent: 'Toptalent',
  anbeankampus: 'Anbean Kampüs',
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
export function cardModel(job: Pick<Job, 'title' | 'company' | 'location' | 'source' | 'url' | 'posted_at' | 'collected_at' | 'ai_eval'> & Partial<Pick<Job, 'ats' | 'ats_score'>>, now: Date = new Date()) {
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
    why: e.gate || fitSummary(e.breakdown) || e.reason || e.reasons[0] || '',
    prefilter: e.prefilter,
    ...atsLine(job),
  };
}

function atsLine(job: Partial<Pick<Job, 'ats' | 'ats_score'>>) {
  const a = atsOf({ ats: job.ats ?? {}, ats_score: job.ats_score ?? null } as Pick<Job, 'ats' | 'ats_score'>);
  const hasNew = a.packetScore != null || a.potentialScore != null;
  const shown = a.packetScore ?? a.baseScore ?? a.score;
  return {
    atsText: shown != null ? `ATS ${shown}` : '',
    atsPotential: hasNew && a.packetScore == null && a.potentialScore != null ? `→ ${a.potentialScore} mümkün` : '',
  };
}
