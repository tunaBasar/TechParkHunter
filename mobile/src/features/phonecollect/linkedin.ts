/**
 * LinkedIn herkese açık iş arama (jobs-guest) yanıtlarından ilan çıkarma. Saf fonksiyonlar (birim testli).
 * Kullanıcının LinkedIn oturumu kullanılmaz: istekler giriş gerektirmeyen guest adreslerine gider.
 */
import type { IngestJob } from '@/api/schemas';
import { decodeEntities, stripTags } from './extract';

export const GUEST_LIST = 'https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search';
export const DEFAULT_DETAIL_TEMPLATE = 'https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{id}';
export const MAX_PAGES_PER_QUERY = 2;
export const MAX_DETAILS = 20;

/** Bekleme aralıkları (ms): sorgu (liste sayfası) arası 2-4 sn, ayrıntı arası 1,5-3 sn. 429 kuralı ayrı (5-12 sn). */
export const QUERY_DELAY: [number, number] = [2000, 4000];
export const DETAIL_DELAY: [number, number] = [1500, 3000];
export const between = ([a, b]: [number, number], rand = Math.random) => a + Math.floor(rand() * (b - a));

/** Adresteki zaman penceresi (f_TPR=rN, saniye); yoksa sınırsız. */
export function windowSeconds(url: string): number {
  const m = /[?&]f_TPR=r(\d+)/.exec(url);
  return m ? Number(m[1]) : Infinity;
}

/** 2. sayfa yalnız pencere 24 saatten uzunsa. */
export const allowsSecondPage = (url: string) => windowSeconds(url) > 86400;

export const viewUrl = (id: string) => `https://www.linkedin.com/jobs/view/${id}`;

/** Durma nedeni: o günkü LinkedIn toplaması biter. Boş sonuç durdurma sebebi değildir. */
export type StopReason = 'rate_limited' | 'verify';

export const STOP_TEXT: Record<StopReason, string> = {
  rate_limited: 'LinkedIn istekleri sınırladı, bugünlük toplama durdu.',
  verify: 'LinkedIn doğrulama istedi, bugünlük toplama durdu.',
};

/** Bütün sorgular boş döndüğünde gösterilen tek satır. */
export const ALL_EMPTY_TEXT = 'LinkedIn bu aramalarda ilan bulamadı.';

/** 429: aralıklı gelebilir, tek başına günlük durdurma sebebi değil (yeniden denenir). */
export const isThrottled = (m: { status?: number } | null | undefined): boolean => m?.status === 429;

/** rate_limited kilidi bu kadar sonra açılır (verify gün sonuna kadar). */
export const RATE_LIMIT_LOCK_MS = 2 * 3600_000;

/** Adres LinkedIn'in herkese açık arama adresine çevrilir (www.linkedin.com/jobs/search da kabul). */
export function toGuestListUrl(url: string): string {
  const m = /^https?:\/\/[^/]*linkedin\.com(\/[^?#]*)?(\?[^#]*)?/i.exec(url || '');
  if (!m) return url;
  if ((m[1] || '').includes('/jobs-guest/')) return url;
  return `${GUEST_LIST}${m[2] || ''}`;
}

/** `start` parametresi (yoksa 0). */
export function startOf(url: string): number {
  const m = /[?&]start=(\d+)/.exec(url);
  return m ? Number(m[1]) : 0;
}

export function withStart(url: string, start: number): string {
  if (/[?&]start=\d+/.test(url)) return url.replace(/([?&]start=)\d+/, `$1${start}`);
  return `${url}${url.includes('?') ? '&' : '?'}start=${start}`;
}

/** Aynı sorgunun sayfaları tek anahtarda: start dışındaki her şey. */
export function queryKey(url: string): string {
  return url.replace(/([?&])start=\d+&?/, '$1').replace(/[?&]$/, '');
}

/** Sunucunun verdiği adresleri sorgu başına en çok 2 sayfalık gruplara ayırır. */
export function planQueries(urls: string[]): string[][] {
  const groups = new Map<string, string[]>();
  for (const raw of urls) {
    const u = toGuestListUrl(raw);
    const k = queryKey(u);
    const g = groups.get(k) ?? [];
    if (!g.includes(u)) g.push(u);
    groups.set(k, g);
  }
  return [...groups.values()].map((g) => g.sort((a, b) => startOf(a) - startOf(b)).slice(0, MAX_PAGES_PER_QUERY));
}

export function detailUrl(template: string | null | undefined, id: string): string {
  return (template || DEFAULT_DETAIL_TEMPLATE).replace('{id}', encodeURIComponent(id));
}

/**
 * Yanıt durdurma gerektiriyor mu? 999 (LinkedIn'in bot yanıtı), authwall/checkpoint/giriş sayfası,
 * captcha. Boş gövde durdurma değildir: o sorgunun sonucu yoktur (`empty`).
 */
export function stopReason(m: { url?: string; title?: string; html?: string; status?: number }): StopReason | null {
  if (m.status === 999) return 'rate_limited';
  const u = (m.url || '').toLowerCase();
  if (/\/(authwall|checkpoint|uas\/login|login|signup)/.test(u)) return 'verify';
  const t = (m.title || '').toLowerCase();
  if (/(security verification|security check|güvenlik doğrulaması|sign in|oturum aç|let'?s do a quick security check)/.test(t)) return 'verify';
  const h = (m.html || '').slice(0, 300_000);
  if (/(captcha-internal|challenge-dialog|g-recaptcha|arkose|funcaptcha)/i.test(h) && !/data-entity-urn="urn:li:jobPosting/.test(h)) return 'verify';
  return null;
}

/** HTML'in görünür metni yok mu (guest arama sonuç bulamayınca 200 ile boş gövde döner). */
export function isEmptyBody(html: string): boolean {
  const body = /<body[^>]*>([\s\S]*)<\/body>/i.exec(html || '')?.[1] ?? html ?? '';
  return stripTags(body.replace(/<!--[\s\S]*?-->/g, '')) === '';
}

function firstText(seg: string, cls: string): string {
  const m = new RegExp(`<([a-z0-9]+)[^>]*class="[^"]*\\b${cls}\\b[^"]*"[^>]*>([\\s\\S]*?)</\\1>`, 'i').exec(seg);
  return m ? stripTags(m[2]) : '';
}

const ID_RE = /^\d{6,20}$/;

/** Bağlantıdan iş kimliği: /jobs/view/slug-123456 ya da currentJobId=123456. */
export function idFromHref(href: string): string {
  const h = decodeEntities(href || '');
  return /\/jobs\/view\/(?:[^/?#]*-)?(\d{6,20})(?:[/?#]|$)/.exec(h)?.[1] ?? /[?&]currentJobId=(\d{6,20})/.exec(h)?.[1] ?? '';
}

/** Liste yanıtındaki kartlar (li > base-card / base-search-card). */
export function parseLinkedinList(html: string, max = 25): IngestJob[] {
  const out: IngestJob[] = [];
  const seen = new Set<string>();
  const segs = (html || '').split(/<li\b[^>]*>/i).slice(1);
  for (const seg of segs) {
    if (out.length >= max) break;
    if (!/base-(search-)?card/.test(seg)) continue;
    let id = /data-entity-urn="urn:li:job(?:Posting)?:(\d+)"/.exec(seg)?.[1] ?? '';
    if (!ID_RE.test(id)) id = idFromHref(/<a[^>]*class="[^"]*base-card__full-link[^"]*"[^>]*href="([^"]+)"/i.exec(seg)?.[1] ?? /href="([^"]*\/jobs\/view\/[^"]+)"/i.exec(seg)?.[1] ?? '');
    if (!ID_RE.test(id) || seen.has(id)) continue;
    const title = firstText(seg, 'base-search-card__title') || firstText(seg, 'sr-only');
    if (!title) continue;
    seen.add(id);
    const job: IngestJob = { external_id: id, title, company: firstText(seg, 'base-search-card__subtitle'), url: viewUrl(id) };
    const loc = firstText(seg, 'job-search-card__location');
    if (loc) job.location = loc;
    const dt = /<time[^>]*datetime="([^"]+)"/i.exec(seg)?.[1];
    if (dt && !Number.isNaN(new Date(dt).getTime())) job.posted_at = new Date(dt).toISOString();
    out.push(job);
  }
  return out;
}

/** Paragraf ve madde yapısını koruyarak düz metin. */
export function htmlToText(s: string): string {
  const t = s
    .replace(/<script[\s\S]*?<\/script>/gi, ' ')
    .replace(/<br\s*\/?>/gi, '\n')
    .replace(/<li[^>]*>/gi, '\n- ')
    .replace(/<\/(p|div|ul|ol|h[1-6])>/gi, '\n')
    .replace(/<[^>]+>/g, '');
  return decodeEntities(t)
    .split('\n')
    .map((l) => l.replace(/[ \t\u00a0]+/g, ' ').trim())
    .filter((l, i, a) => l || (i > 0 && a[i - 1]))
    .join('\n')
    .replace(/\n{3,}/g, '\n\n')
    .trim();
}

/** Ayrıntı yanıtından açıklama (show-more-less-html__markup ya da description__text). */
export function parseLinkedinDetail(html: string): { description: string } | null {
  const h = html || '';
  const i = h.search(/class="[^"]*\b(show-more-less-html__markup|description__text)\b/);
  if (i < 0) return null;
  const start = h.indexOf('>', i) + 1;
  // Açıklama kutusu bir sonraki "show-more-less-html__button" ya da ölçüt listesine kadar.
  const ends = [h.indexOf('show-more-less-html__button', start), h.indexOf('description__job-criteria', start)].filter((x) => x > 0);
  const end = ends.length ? Math.min(...ends) : start + 40_000;
  const text = htmlToText(h.slice(start, h.lastIndexOf('<', end)));
  return text ? { description: text.slice(0, 20_000) } : null;
}

export type ListResult = { kind: 'jobs'; jobs: IngestJob[] } | { kind: 'empty' } | { kind: 'stop'; reason: StopReason };

export function extractLinkedinList(m: { url?: string; title?: string; html?: string; status?: number }, max = 25): ListResult {
  const r = stopReason(m);
  if (r) return { kind: 'stop', reason: r };
  if (isEmptyBody(m.html || '')) return { kind: 'empty' };
  return { kind: 'jobs', jobs: parseLinkedinList(m.html || '', max) };
}

/** Bugünün yerel tarihi (YYYY-MM-DD): durdurma bu güne yazılır. */
export function dayKey(now: number): string {
  const d = new Date(now);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}
