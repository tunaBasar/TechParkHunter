/**
 * Telefon tarafı toplama: GET /api/jobs/phone-sources adreslerini gizli WebView'da sırayla açar,
 * ilanları çıkarır, POST /api/jobs/ingest ile gönderir. Bağımlılıklar dışarıdan verilir (testli).
 * LinkedIn ve Indeed aynı anda, her biri kendi gizli sayfası ve hız sınırıyla; biri durursa öteki sürer.
 * Indeed: arama sonuç sayfaları. LinkedIn: herkese açık jobs-guest liste ve ayrıntı yanıtları, oturumsuz.
 */
import type { IngestResult, LiveSite, PhoneSource } from '@/api/schemas';
import type { IngestJob } from '@/api/schemas';
import { extractIndeed, humanDelay, mergeJobs } from './extract';
import {
  ALL_EMPTY_TEXT,
  DETAIL_DELAY,
  MAX_DETAILS,
  QUERY_DELAY,
  STOP_TEXT,
  allowsSecondPage,
  between,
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
  /** Adresi sitenin gizli sayfasında açar; {url,title,html,status?} ya da null (zaman aşımı). */
  load: (url: string, site: string) => Promise<Record<string, unknown> | null>;
  ingest: (site: string, jobs: IngestJob[]) => Promise<IngestResult>;
  sleep: (ms: number) => Promise<void>;
  /** Verilirse bütün beklemeler bu (test); yoksa site ve istek türüne göre. */
  delay?: () => number;
  /** Her adres sonrası ilerleme (site, biten, toplam). */
  progress?: (site: string, done: number, total: number) => void;
  cancelled?: () => boolean;
  /** LinkedIn bugün durduruldu mu (999/doğrulama/art arda 429 sonrası). */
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
  /** LinkedIn: denenen sorgu sayısı ve sonuçsuz (boş gövde) dönenler. */
  linkedinQueries?: number;
  linkedinEmpty?: number;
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
  const total = src.urls.length;
  d.progress?.(src.site, 0, total);
  for (let i = 0; i < src.urls.length; i++) {
    if (d.cancelled?.()) break;
    if (i > 0) await d.sleep((d.delay ?? humanDelay)());
    const m = asMsg(await d.load(src.urls[i], src.site), src.urls[i]);
    d.progress?.(src.site, i + 1, total);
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
  const wait = async (range: [number, number]) => {
    if (requests++ > 0) await d.sleep(d.delay ? d.delay() : between(range));
  };
  const plan = planQueries(src.urls);
  let done = 0;
  let total = plan.length;
  const tick = () => d.progress?.(src.site, ++done, Math.max(total, done));
  d.progress?.(src.site, 0, total);
  const stop = async (reason: StopReason) => {
    sum.linkedinStop = reason;
    await d.stopLinkedin?.(reason).catch(() => {});
  };
  /** İstek; 429'da 5-12 sn bekleyip en çok 2 kez daha dener. 'throttled': 3 denemede de 429. */
  const fetchLi = async (url: string): Promise<Msg | null | 'throttled'> => {
    for (let t = 0; t < LI_TRIES; t++) {
      if (t > 0) await d.sleep(5000 + Math.random() * 7000);
      const m = asMsg(await d.load(url, src.site), url);
      if (!isThrottled(m)) return m;
    }
    return 'throttled';
  };
  const lists: IngestJob[][] = [];
  let streak = 0;
  outer: for (const pages of plan) {
    // 2. sayfa yalnız ilk sayfa doluysa ve pencere 24 saatten uzunsa.
    const todo = [pages[0]];
    let counted = false;
    for (let p = 0; p < todo.length && p < 2; p++) {
      if (d.cancelled?.()) break outer;
      if (p > 0) total++;
      await wait(QUERY_DELAY);
      let m = await fetchLi(todo[p]);
      tick();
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
      if (r.kind === 'empty' && p === 0) {
        // İlk sayfada boş gövde yükleme aksaklığı olabilir: bir kez yeniden dene.
        await wait(QUERY_DELAY);
        m = await fetchLi(todo[p]);
        if (m === 'throttled' || !m) {
          sum.failed++;
          if (m === 'throttled' && ++streak >= LI_STREAK) {
            await stop('rate_limited');
            break outer;
          }
          break;
        }
        streak = 0;
        r = extractLinkedinList(m, src.max_per_url);
      }
      if (!counted) {
        counted = true;
        sum.linkedinQueries = (sum.linkedinQueries ?? 0) + 1;
      }
      if (r.kind === 'stop') {
        await stop(r.reason);
        break outer;
      }
      if (r.kind === 'empty') {
        // Boş gövde: bu sorgunun (ya da sonraki sayfanın) sonucu yok. Sorgu atlanır, toplama sürer.
        if (p === 0) sum.linkedinEmpty = (sum.linkedinEmpty ?? 0) + 1;
        break;
      }
      sum.pages++;
      lists.push(r.jobs);
      if (todo.length === 1 && r.jobs.length >= LIST_PAGE && allowsSecondPage(todo[0])) todo.push(pages[1] ?? withStart(todo[0], startOf(todo[0]) + r.jobs.length));
    }
  }
  const jobs = mergeJobs(lists);
  const limit = Math.min(MAX_DETAILS, src.max_details ?? MAX_DETAILS);
  if (!sum.linkedinStop) {
    let detailStreak = 0;
    // Bilinen ilanlar listede kalır (sunucu günceller), ayrıntı hakkı yalnız yenilere harcanır.
    const known = new Set(src.known_ids ?? []);
    const fresh = jobs.filter((j) => !known.has(j.external_id)).slice(0, limit);
    total = done + fresh.length;
    for (const job of fresh) {
      if (d.cancelled?.()) break;
      await wait(DETAIL_DELAY);
      const url = detailUrl(src.detail_url_template, job.external_id);
      const m = await fetchLi(url);
      tick();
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
  // Siteler aynı anda; her sitenin ingest'i kendi toplaması bitince. Birinin hatası ötekini durdurmaz.
  await Promise.all(sources.map((src) => collectSite(src, d, sum).catch(() => void (sum.failed += 1))));
  return sum;
}

async function collectSite(src: PhoneSource, d: CollectDeps, sum: CollectSummary): Promise<void> {
  {
    if (d.cancelled?.()) return;
    const li = src.site.toLowerCase() === 'linkedin';
    if (li && (await d.linkedinStopped?.().catch(() => false))) return;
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
  }
}

/**
 * phone-progress gönderici: site başına en sık `minMs`'de bir (son değer, done===total, her zaman gider);
 * 404/405'te (eski sunucu) bir daha denemez. Hata yutulur.
 */
export function progressReporter(post: (site: string, done: number, total: number) => Promise<unknown>, now: () => number = Date.now, minMs = 5000, isGone: (e: unknown) => boolean = () => false) {
  const last = new Map<string, number>();
  let gone = false;
  return (site: string, done: number, total: number) => {
    if (gone) return;
    const t = now();
    const prev = last.get(site);
    const final = total > 0 && done >= total;
    if (prev !== undefined && t - prev < minMs && !final) return;
    last.set(site, t);
    void post(site, done, total).catch((e) => {
      if (isGone(e)) gone = true;
    });
  };
}

export function summaryText(s: CollectSummary): string {
  if (s.verify) return VERIFY_TEXT;
  const stop = s.linkedinStop ? ` ${STOP_TEXT[s.linkedinStop]}` : linkedinAllEmpty(s) ? ` ${ALL_EMPTY_TEXT}` : '';
  if (!s.pages && s.failed) return `Telefondan ilan alınamadı: sayfalar açılmadı.${stop}`;
  if (!s.found) return `Telefondan yeni ilan bulunamadı.${stop}`;
  return `Telefondan ${s.found} ilan alındı: ${s.created} yeni, ${s.updated} güncellendi.${stop}`;
}

/** LinkedIn'de denenen bütün sorgular sonuçsuz mu döndü. */
export function linkedinAllEmpty(s: Pick<CollectSummary, 'linkedinQueries' | 'linkedinEmpty'> | null | undefined): boolean {
  return !!s?.linkedinQueries && s.linkedinEmpty === s.linkedinQueries;
}
