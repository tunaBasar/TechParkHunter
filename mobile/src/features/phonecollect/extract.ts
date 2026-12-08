/**
 * Indeed arama sonucu sayfasından ilan çıkarma. Saf fonksiyonlar: gizli WebView sayfanın HTML'ini
 * gönderir, ayrıştırma burada yapılır (birim testli, DOM gerekmez).
 * Önce sayfa içi JSON (window.mosaic.providerData["mosaic-provider-jobcards"]), yoksa kart HTML'i.
 */
import type { IngestJob } from '@/api/schemas';

const MOSAIC_KEY = 'mosaic-provider-jobcards';

/** Doğrulama/captcha sayfası mı? (Cloudflare, hCaptcha, Indeed "Ek Doğrulama Gerekiyor") */
export function isVerificationPage(title: string, html: string): boolean {
  const t = (title || '').toLowerCase();
  if (/(security check|just a moment|bir dakika|ek doğrulama|attention required|güvenlik kontrolü|verify you are human)/.test(t)) return true;
  const h = (html || '').slice(0, 200_000);
  return /(challenge-platform|cf-turnstile|id="challenge-form"|h-captcha|hcaptcha\.com|g-recaptcha)/i.test(h) && !/data-jk=/.test(h);
}

const ENT: Record<string, string> = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'", nbsp: ' ', '#39': "'" };
export function decodeEntities(s: string): string {
  return s.replace(/&(#x[0-9a-f]+|#\d+|[a-z]+\d*);/gi, (m, e: string) => {
    if (e[0] === '#') {
      const n = e[1] === 'x' || e[1] === 'X' ? parseInt(e.slice(2), 16) : parseInt(e.slice(1), 10);
      return Number.isFinite(n) ? String.fromCodePoint(n) : m;
    }
    return ENT[e.toLowerCase()] ?? m;
  });
}

export function stripTags(s: string): string {
  return decodeEntities(s.replace(/<script[\s\S]*?<\/script>/gi, ' ').replace(/<[^>]+>/g, ' ')).replace(/\s+/g, ' ').trim();
}

/** `start` konumundaki `{` ile eşleşen kapanış `}` dahil JSON metni (dizgi içindeki ayraçlar sayılmaz). */
function balancedObject(src: string, start: number): string | null {
  if (src[start] !== '{') return null;
  let depth = 0;
  let inStr = false;
  let esc = false;
  for (let i = start; i < src.length; i++) {
    const ch = src[i];
    if (inStr) {
      if (esc) esc = false;
      else if (ch === '\\') esc = true;
      else if (ch === '"') inStr = false;
      continue;
    }
    if (ch === '"') inStr = true;
    else if (ch === '{') depth++;
    else if (ch === '}') {
      depth--;
      if (depth === 0) return src.slice(start, i + 1);
    }
  }
  return null;
}

type MosaicResult = {
  jobkey?: unknown;
  title?: unknown;
  displayTitle?: unknown;
  company?: unknown;
  truncatedCompany?: unknown;
  formattedLocation?: unknown;
  snippet?: unknown;
  pubDate?: unknown;
};

const str = (v: unknown) => (typeof v === 'string' ? v : '');

export function viewUrl(base: string, jk: string): string {
  return `${base.replace(/\/+$/, '')}/viewjob?jk=${encodeURIComponent(jk)}`;
}

export function originOf(url: string): string {
  const m = /^(https?:\/\/[^/?#]+)/i.exec(url || '');
  return m ? m[1] : 'https://tr.indeed.com';
}

const JK_RE = /^[0-9a-f]{8,32}$/i;

/** Sayfa içi JSON'dan ilanlar; JSON yoksa null. */
export function fromMosaic(html: string, base: string): IngestJob[] | null {
  const m = new RegExp(`\\[["']${MOSAIC_KEY}["']\\]\\s*=\\s*\\{`).exec(html);
  if (!m) return null;
  const raw = balancedObject(html, m.index + m[0].length - 1);
  if (!raw) return null;
  let data: { metaData?: { mosaicProviderJobCardsModel?: { results?: MosaicResult[] } } };
  try {
    data = JSON.parse(raw);
  } catch {
    return null;
  }
  const results = data?.metaData?.mosaicProviderJobCardsModel?.results;
  if (!Array.isArray(results)) return null;
  const out: IngestJob[] = [];
  for (const r of results) {
    const jk = str(r.jobkey);
    const title = (str(r.displayTitle) || str(r.title)).trim();
    if (!JK_RE.test(jk) || !title) continue;
    const job: IngestJob = { external_id: jk, title, company: (str(r.company) || str(r.truncatedCompany)).trim(), url: viewUrl(base, jk) };
    const loc = str(r.formattedLocation).trim();
    if (loc) job.location = loc;
    const desc = stripTags(str(r.snippet));
    if (desc) job.description = desc;
    if (typeof r.pubDate === 'number' && r.pubDate > 0) job.posted_at = new Date(r.pubDate).toISOString();
    out.push(job);
  }
  return out;
}

function testIdText(seg: string, id: string): string {
  const m = new RegExp(`data-testid="${id}"[^>]*>([\\s\\S]*?)</(?:span|div|a)>`, 'i').exec(seg);
  return m ? stripTags(m[1]) : '';
}

/** Kart HTML'inden ilanlar (data-jk bağlantıları, data-testid alanları). */
export function fromDom(html: string, base: string): IngestJob[] {
  const re = /<a\b[^>]*\bdata-jk="([^"]+)"[^>]*>([\s\S]*?)<\/a>/gi;
  const hits: { jk: string; inner: string; tag: string; at: number; end: number }[] = [];
  let m: RegExpExecArray | null;
  while ((m = re.exec(html))) hits.push({ jk: m[1], inner: m[2], tag: m[0].slice(0, m[0].indexOf('>') + 1), at: m.index, end: re.lastIndex });
  const out: IngestJob[] = [];
  const seen = new Set<string>();
  hits.forEach((h, i) => {
    if (!JK_RE.test(h.jk) || seen.has(h.jk)) return;
    const titleAttr = /<span[^>]*\btitle="([^"]+)"/i.exec(h.inner)?.[1];
    const title = titleAttr ? decodeEntities(titleAttr).trim() : stripTags(h.inner);
    if (!title) return;
    seen.add(h.jk);
    // Kart: bu bağlantıdan sonraki bağlantıya kadar.
    const seg = html.slice(h.end, i + 1 < hits.length ? hits[i + 1].at : h.end + 6000);
    const job: IngestJob = { external_id: h.jk, title, company: testIdText(seg, 'company-name'), url: viewUrl(base, h.jk) };
    const loc = testIdText(seg, 'text-location');
    if (loc) job.location = loc;
    out.push(job);
  });
  return out;
}

export type Extracted = { kind: 'jobs'; jobs: IngestJob[]; via: 'json' | 'dom' } | { kind: 'verify' };

export function extractIndeed(pageUrl: string, title: string, html: string, max = 30): Extracted {
  if (isVerificationPage(title, html)) return { kind: 'verify' };
  const base = originOf(pageUrl);
  const j = fromMosaic(html, base);
  if (j && j.length) return { kind: 'jobs', jobs: j.slice(0, max), via: 'json' };
  return { kind: 'jobs', jobs: fromDom(html, base).slice(0, max), via: 'dom' };
}

/** Aynı external_id bir kez; en fazla 200 (sunucu sınırı). */
export function mergeJobs(lists: IngestJob[][]): IngestJob[] {
  const seen = new Set<string>();
  const out: IngestJob[] = [];
  for (const l of lists) for (const j of l) if (!seen.has(j.external_id) && out.length < 200) {
    seen.add(j.external_id);
    out.push(j);
  }
  return out;
}

export const COLLECT_INTERVAL_MS = 6 * 60 * 60 * 1000;

/** Öne gelişte toplama zamanı geldi mi? */
export function dueForCollect(lastAt: number | null, now: number): boolean {
  return !lastAt || now - lastAt >= COLLECT_INTERVAL_MS;
}

/** İnsan hızı: adres başına 4-8 sn arası bekleme. */
export function humanDelay(rand = Math.random): number {
  return 4000 + Math.floor(rand() * 4000);
}

/** Sayfaya enjekte edilen betik: yüklemeden sonra kısa bekleyip HTML'i ve başlığı gönderir. */
export const INJECT_HARVEST = `(function(){
  try {
    if (window.__tphHarvest) return; window.__tphHarvest = true;
    setTimeout(function(){
      var h = document.documentElement ? document.documentElement.outerHTML : '';
      if (h.length > 4000000) h = h.slice(0, 4000000);
      window.ReactNativeWebView.postMessage(JSON.stringify({ k: 'harvest', url: location.href, title: document.title || '', html: h }));
    }, 2500);
  } catch(e) {}
})(); true;`;
