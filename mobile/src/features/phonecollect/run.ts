/**
 * Telefon tarafı toplama: GET /api/jobs/phone-sources adreslerini gizli WebView'da sırayla açar,
 * ilanları çıkarır, POST /api/jobs/ingest ile gönderir. Bağımlılıklar dışarıdan verilir (testli).
 */
import type { IngestResult, LiveSite, PhoneSource } from '@/api/schemas';
import type { IngestJob } from '@/api/schemas';
import { extractIndeed, humanDelay, mergeJobs } from './extract';

export const VERIFY_TEXT = "Indeed doğrulama istiyor, Platformlar'dan Indeed'i açıp doğrula.";

export type CollectDeps = {
  sites: () => Promise<LiveSite[]>;
  sources: () => Promise<PhoneSource[]>;
  /** Adresi gizli sayfada açar; {url,title,html} ya da null (zaman aşımı). */
  load: (url: string) => Promise<Record<string, unknown> | null>;
  ingest: (site: string, jobs: IngestJob[]) => Promise<IngestResult>;
  sleep: (ms: number) => Promise<void>;
  delay?: () => number;
  cancelled?: () => boolean;
};

export type CollectSummary = {
  pages: number;
  found: number;
  created: number;
  updated: number;
  verify: boolean;
  failed: number;
};

export async function runPhoneCollect(d: CollectDeps): Promise<CollectSummary> {
  const sum: CollectSummary = { pages: 0, found: 0, created: 0, updated: 0, verify: false, failed: 0 };
  const sites = await d.sites();
  const phoneSites = new Set(sites.filter((s) => s.phone_collect).map((s) => s.site));
  if (!phoneSites.size) return sum;
  const sources = (await d.sources()).filter((s) => phoneSites.has(s.site));
  for (const src of sources) {
    const lists: IngestJob[][] = [];
    for (let i = 0; i < src.urls.length; i++) {
      if (d.cancelled?.()) break;
      if (i > 0) await d.sleep((d.delay ?? humanDelay)());
      const m = await d.load(src.urls[i]);
      if (!m || typeof m.html !== 'string') {
        sum.failed++;
        continue;
      }
      sum.pages++;
      const r = extractIndeed(String(m.url ?? src.urls[i]), String(m.title ?? ''), m.html, src.max_per_url);
      if (r.kind === 'verify') {
        sum.verify = true;
        break;
      }
      lists.push(r.jobs);
    }
    const jobs = mergeJobs(lists);
    sum.found += jobs.length;
    if (jobs.length) {
      const r = await d.ingest(src.site, jobs);
      sum.created += r.created;
      sum.updated += r.updated;
    }
    if (sum.verify) break;
  }
  return sum;
}

export function summaryText(s: CollectSummary): string {
  if (s.verify) return VERIFY_TEXT;
  if (!s.pages && s.failed) return 'Telefondan ilan alınamadı: sayfalar açılmadı.';
  if (!s.found) return 'Telefondan yeni ilan bulunamadı.';
  return `Telefondan ${s.found} ilan alındı: ${s.created} yeni, ${s.updated} güncellendi.`;
}
