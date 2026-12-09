import { describe, expect, it, jest } from '@jest/globals';
import fs from 'node:fs';
import path from 'node:path';
import { LiveSites } from '@/api/schemas';
import { runPhoneCollect, summaryText, VERIFY_TEXT, type CollectDeps } from '../run';

const fx = (n: string) => fs.readFileSync(path.join(__dirname, 'fixtures', n), 'utf8');
const SITES = LiveSites.parse([
  { site: 'linkedin', label: 'LinkedIn', login_url: 'https://www.linkedin.com/login', server_reachable: true, phone_collect: false, check: 'server' },
  { site: 'indeed', label: 'Indeed', login_url: 'https://secure.indeed.com/auth', server_reachable: false, phone_collect: true, check: 'phone' },
]);

function deps(pages: Record<string, { title: string; html: string } | null>, over: Partial<CollectDeps> = {}) {
  const ingest = jest.fn(async (_s: string, jobs: unknown[]) => ({ received: jobs.length, created: jobs.length, updated: 0, skipped: 0 }));
  const sleep = jest.fn(async (_ms: number) => {});
  const load = jest.fn(async (url: string) => (pages[url] ? { url, ...pages[url] } : null));
  const d: CollectDeps = {
    sites: async () => SITES,
    sources: async () => [
      { site: 'indeed', urls: Object.keys(pages), max_per_url: 30 },
      { site: 'linkedin', urls: ['https://www.linkedin.com/jobs/search'], max_per_url: 30 },
    ],
    load,
    ingest: ingest as CollectDeps['ingest'],
    sleep,
    delay: () => 5000,
    ...over,
  };
  return { d, ingest, sleep, load };
}

describe('runPhoneCollect', () => {
  it('yalnız phone_collect sitelerini açar, sırayla bekler, tek ingest gönderir', async () => {
    const { d, ingest, sleep, load } = deps({
      'https://tr.indeed.com/jobs?q=a': { title: 'a', html: fx('indeed_mosaic.html') },
      'https://tr.indeed.com/jobs?q=b': { title: 'b', html: fx('indeed_dom.html') },
    });
    const s = await runPhoneCollect(d);
    expect(load).toHaveBeenCalledTimes(2);
    expect(load.mock.calls.map((c) => c[0])).not.toContain('https://www.linkedin.com/jobs/search');
    expect(sleep).toHaveBeenCalledTimes(1);
    expect(sleep).toHaveBeenCalledWith(5000);
    expect(ingest).toHaveBeenCalledTimes(1);
    expect(ingest.mock.calls[0][0]).toBe('indeed');
    expect(s).toEqual({ pages: 2, found: 4, created: 4, updated: 0, verify: false, failed: 0, bySite: { indeed: { found: 4, created: 4, updated: 0 } } });
    expect(summaryText(s)).toBe('Telefondan 4 ilan alındı: 4 yeni, 0 güncellendi.');
  });

  it('doğrulama sayfasında durur, o ana kadarkini gönderir', async () => {
    const { d, ingest, load } = deps({
      'https://tr.indeed.com/jobs?q=a': { title: 'a', html: fx('indeed_dom.html') },
      'https://tr.indeed.com/jobs?q=b': { title: 'Ek Doğrulama Gerekiyor', html: fx('indeed_verify.html') },
      'https://tr.indeed.com/jobs?q=c': { title: 'c', html: fx('indeed_mosaic.html') },
    });
    const s = await runPhoneCollect(d);
    expect(load).toHaveBeenCalledTimes(2);
    expect(s.verify).toBe(true);
    expect(ingest).toHaveBeenCalledTimes(1);
    expect(summaryText(s)).toBe(VERIFY_TEXT);
  });

  it('phone_collect site yoksa hiçbir şey açmaz', async () => {
    const { d, load } = deps({ 'https://tr.indeed.com/jobs?q=a': null }, { sites: async () => SITES.filter((x) => x.site !== 'indeed') });
    await runPhoneCollect(d);
    expect(load).not.toHaveBeenCalled();
  });

  it('açılmayan sayfa', async () => {
    const { d, ingest } = deps({ 'https://tr.indeed.com/jobs?q=a': null });
    const s = await runPhoneCollect(d);
    expect(ingest).not.toHaveBeenCalled();
    expect(summaryText(s)).toBe('Telefondan ilan alınamadı: sayfalar açılmadı.');
  });
});
