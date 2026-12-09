/**
 * Telefon tarafı toplama: GET /api/jobs/phone-sources adreslerini gizli WebView'da sırayla açar,
 * ilanları çıkarır, POST /api/jobs/ingest ile gönderir. Bağımlılıklar dışarıdan verilir (testli).
 * Indeed: arama sonuç sayfaları. LinkedIn: herkese açık jobs-guest liste ve ayrıntı yanıtları, oturumsuz.
 */
import type { IngestResult, LiveSite, PhoneSource } from '@/api/schemas';
import type { IngestJob } from '@/api/schemas';
import { extractIndeed, humanDelay, mergeJobs } from './extract';
import {
  MAX_DETAILS,
  STOP_TEXT,
  detailUrl,
  extractLinkedinList,
  isThrottled,
  parseLinkedinDetail,
  planQueries,
  startOf,
  stopReason,
  withStart,
  type StopReason,
} from './linkedin';

export const VERIFY_TEXT = "Indeed doğrulama istiyor, Platformlar'dan Indeed'i açıp doğrula.";

export type CollectDeps = {
  sites: () => Promise<LiveSite[]>;
  sources: () => Promise<PhoneSource[]>;
  /** Adresi gizli sayfada açar; {url,title,html,status?} ya da null (zaman aşımı). */
  load: (url: string) => Promise<Record<string, unknown> | null>;
  ingest: (site: string, jobs: IngestJob[]) => Promise<IngestResult>;
  sleep: (ms: number) => Promise<void>;
  delay?: () => number;
  cancelled?: () => boolean;
  /** LinkedIn bugün durduruldu mu (429/999/doğrulama/boş yanıt sonrası). */
  linkedinStopped?: () => Promise<boolean>;
  stopLinkedin?: (reason: StopReason) => Promise<void>;
};

export type SiteCount = { found: number; created: number; updated: number };

export type CollectSummary = {
  pages: number;
  found: number;
  created: number;
  updated: number;
  verify: boolean;
  failed: number;
  bySite: Record<string, SiteCount>;
  linkedinStop?: StopReason;
};

const LIST_PAGE = 10;

type Msg = { url: string; title: string; html: string; status?: number };

function asMsg(m: Record<string, unknown> | null, url: string): Msg | null {
  if (!m) return null;
  const status = typeof m.status === 'number' ? m.status : undefined;
  if (typeof m.html !== 'string') return status ? { url: String(m.url ?? url), title: '', html: '', status } : null;
  return { url: String(m.url ?? url), title: String(m.title ?? ''), html: m.html, status };
}

async function collectIndeed(src: PhoneSource, d: CollectDeps, sum: CollectSummary): Promise<IngestJob[]> {
  const lists: IngestJob[][] = [];
  for (let i = 0; i < src.urls.length; i++) {
    if (d.cancelled?.()) break;
    if (i > 0) await d.sleep((d.delay ?? humanDelay)());
    const m = asMsg(await d.load(src.urls[i]), src.urls[i]);
    if (!m || !m.html) {
      sum.failed++;
      continue;
    }
    sum.pages++;
    const r = extractIndeed(m.url, m.title, m.html, src.max_per_url);
    if (r.kind === 'verify') {
      sum.verify = true;
      break;
    }
    lists.push(r.jobs);
  }
  return mergeJobs(lists);
}

const LI_TRIES = 3;
const LI_STREAK = 3;

async function collectLinkedin(src: PhoneSource, d: CollectDeps, sum: CollectSummary): Promise<IngestJob[]> {
  let requests = 0;
  const wait = async () => {
    if (requests++ > 0) await d.sleep((d.delay ?? humanDelay)());
  };
  const stop = async (reason: StopReason) => {
    sum.linkedinStop = reason;
    await d.stopLinkedin?.(reason).catch(() => {});
  };
  /** İstek; 429'da 5-12 sn bekleyip en çok 2 kez daha dener. 'throttled': 3 denemede de 429. */
  const fetchLi = async (url: string): Promise<Msg | null | 'throttled'> => {
    for (let t = 0; t < LI_TRIES; t++) {
      if (t > 0) await d.sleep(5000 + Math.random() * 7000);
      const m = asMsg(await d.load(url), url);
      if (!isThrottled(m)) return m;
    }
    return 'throttled';
  };
  const lists: IngestJob[][] = [];
  let streak = 0;
  outer: for (const pages of planQueries(src.urls)) {
    const todo = [...pages];
    for (let p = 0; p < todo.length && p < 2; p++) {
      if (d.cancelled?.()) break outer;
      await wait();
      let m = await fetchLi(todo[p]);
      if (m === 'throttled') {
        sum.failed++;
        if (++streak >= LI_STREAK) {
          await stop('rate_limited');
          break outer;
        }
        break; // bu adres (sorgu) atlanır
      }
      streak = 0;
      if (!m) {
        sum.failed++;
        continue;
      }
      let r = extractLinkedinList(m, src.max_per_url);
      if (r.kind === 'stop' && r.reason === 'empty' && p === 0) {
        // İlk sayfada boş gövde ağ/yükleme aksaklığı olabilir: bir kez yeniden dene.
        await wait();
        m = await fetchLi(todo[p]);
        if (m === 'throttled' || !m) {
          sum.failed++;
          if (m === 'throttled' && ++streak >= LI_STREAK) {
            await stop('rate_limited');
            break outer;
          }
          break;
        }
        r = extractLinkedinList(m, src.max_per_url);
      }
      if (r.kind === 'stop') {
        // İkinci sayfada boş gövde sonuçların bittiği anlamına gelir.
        if (r.reason === 'empty' && p > 0) break;
        await stop(r.reason);
        break outer;
      }
      sum.pages++;
      lists.push(r.jobs);
      if (todo.length === 1 && r.jobs.length >= LIST_PAGE) todo.push(withStart(todo[0], startOf(todo[0]) + r.jobs.length));
    }
  }
  const jobs = mergeJobs(lists);
  const limit = Math.min(MAX_DETAILS, src.max_details ?? MAX_DETAILS);
  if (!sum.linkedinStop) {
    let detailStreak = 0;
    for (const job of jobs.slice(0, limit)) {
      if (d.cancelled?.()) break;
      await wait();
      const url = detailUrl(src.detail_url_template, job.external_id);
      const m = await fetchLi(url);
      if (m === 'throttled') {
        // Açıklamasız bırak; ardışık 3 olursa ayrıntıları bırak (günlük durdurma yok).
        if (++detailStreak >= LI_STREAK) break;
        continue;
      }
      detailStreak = 0;
      if (!m) continue;
      const r = stopReason(m);
      if (r) {
        await stop(r);
        break;
      }
      const det = parseLinkedinDetail(m.html);
      if (det) job.description = det.description;
    }
  }
  return jobs;
}

export async function runPhoneCollect(d: CollectDeps): Promise<CollectSummary> {
  const sum: CollectSummary = { pages: 0, found: 0, created: 0, updated: 0, verify: false, failed: 0, bySite: {} };
  const sites = await d.sites();
  const phoneSites = new Set(sites.filter((s) => s.phone_collect).map((s) => s.site));
  if (!phoneSites.size) return sum;
  const sources = (await d.sources()).filter((s) => phoneSites.has(s.site));
  for (const src of sources) {
    if (d.cancelled?.()) break;
    const li = src.site.toLowerCase() === 'linkedin';
    if (li && (await d.linkedinStopped?.().catch(() => false))) continue;
    const jobs = li ? await collectLinkedin(src, d, sum) : await collectIndeed(src, d, sum);
    sum.found += jobs.length;
    const c: SiteCount = { found: jobs.length, created: 0, updated: 0 };
    if (jobs.length) {
      const r = await d.ingest(src.site, jobs);
      c.created = r.created;
      c.updated = r.updated;
      sum.created += r.created;
      sum.updated += r.updated;
    }
    sum.bySite[src.site] = c;
    if (sum.verify) break;
  }
  return sum;
}

export function summaryText(s: CollectSummary): string {
  if (s.verify) return VERIFY_TEXT;
  const stop = s.linkedinStop ? ` ${STOP_TEXT[s.linkedinStop]}` : '';
  if (!s.pages && s.failed) return `Telefondan ilan alınamadı: sayfalar açılmadı.${stop}`;
  if (!s.found) return `Telefondan yeni ilan bulunamadı.${stop}`;
  return `Telefondan ${s.found} ilan alındı: ${s.created} yeni, ${s.updated} güncellendi.${stop}`;
}
