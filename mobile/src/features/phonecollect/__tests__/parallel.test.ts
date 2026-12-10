import { describe, expect, it, jest } from '@jest/globals';
import fs from 'node:fs';
import path from 'node:path';
import { LiveSites, PhoneSources } from '@/api/schemas';
import { DETAIL_DELAY, QUERY_DELAY, allowsSecondPage, between } from '../linkedin';
import { progressReporter, runPhoneCollect, type CollectDeps } from '../run';

const fx = (n: string) => fs.readFileSync(path.join(__dirname, 'fixtures', n), 'utf8');
const LIST = fx(fs.readdirSync(path.join(__dirname, 'fixtures')).find((f) => /linkedin.*list/i.test(f))!);
const DETAIL = fx(fs.readdirSync(path.join(__dirname, 'fixtures')).find((f) => /linkedin.*detail/i.test(f))!);
const SITES = LiveSites.parse([
  { site: 'linkedin', label: 'LinkedIn', login_url: 'https://www.linkedin.com/login', server_reachable: false, phone_collect: true, check: 'phone' },
  { site: 'indeed', label: 'Indeed', login_url: 'https://secure.indeed.com/auth', server_reachable: false, phone_collect: true, check: 'phone' },
]);
const LQ = 'https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search?keywords=backend&f_TPR=r86400&start=0';
const IA = 'https://tr.indeed.com/jobs?q=a';
const IB = 'https://tr.indeed.com/jobs?q=b';

function many(n: number, base: number): string {
  const card = LIST.split('<li>')[1].split('</li>')[0];
  return `<html><body>${Array.from({ length: n }, (_, i) => `<li>${card.replace(/4122793734/g, String(base + i))}</li>`).join('')}</body></html>`;
}

/** Sahte saat: her load 1000 ms, sleep verilen kadar; iki site aynı anda ilerler. */
function clockDeps(handler: (url: string) => Record<string, unknown> | null, over: Partial<CollectDeps> = {}) {
  let t = 0;
  const tick = (ms: number) => new Promise<void>((r) => setTimeout(r, ms)).then(() => void (t = Math.max(t, Date.now())));
  const ingest = jest.fn(async (_s: string, jobs: unknown[]) => ({ received: jobs.length, created: jobs.length, updated: 0, skipped: 0 }));
  const load = jest.fn(async (url: string, _site: string) => {
    await tick(1000);
    return handler(url);
  });
  const d: CollectDeps = {
    sites: async () => SITES,
    sources: async () =>
      PhoneSources.parse([
        { site: 'linkedin', urls: [LQ], max_per_url: 25 },
        { site: 'indeed', urls: [IA, IB], max_per_url: 30 },
      ]),
    load,
    ingest: ingest as CollectDeps['ingest'],
    sleep: (ms) => tick(ms),
    delay: () => 1000,
    ...over,
  };
  return { d, ingest, load, now: () => t };
}

const indeedPage = (url: string) => ({ url, title: 'a', html: fx('indeed_dom.html') });

describe('LinkedIn ve Indeed aynı anda', () => {
  it('toplam süre sıralı toplamdan kısa, her site kendi ingest', async () => {
    jest.useFakeTimers({ now: 0 });
    const { d, ingest, load } = clockDeps((url) => (url.includes('indeed') ? indeedPage(url) : url.includes('/jobPosting/') ? { url, title: '', html: DETAIL } : { url, title: '', html: many(3, 1000000) }));
    const p = runPhoneCollect(d);
    await jest.runAllTimersAsync();
    const s = await p;
    // LinkedIn: 1 liste + 3 ayrıntı = 4 load + 3 bekleme = 7 sn; Indeed: 2 load + 1 bekleme = 3 sn. Sıralı 10, paralel 7.
    expect(Date.now()).toBe(7000);
    expect(load.mock.calls.map((c) => c[1]).slice(0, 2).sort()).toEqual(['indeed', 'linkedin']);
    expect(ingest.mock.calls.map((c) => c[0])).toEqual(['indeed', 'linkedin']);
    expect(s.bySite.linkedin.found).toBe(3);
    expect(s.bySite.indeed.found).toBeGreaterThan(0);
    jest.useRealTimers();
  });

  it('Indeed doğrulama isteyince LinkedIn sürer', async () => {
    const { d, ingest } = clockDeps((url) =>
      url.includes('indeed') ? { url, title: 'Ek Doğrulama Gerekiyor', html: fx('indeed_verify.html') } : url.includes('/jobPosting/') ? { url, title: '', html: DETAIL } : { url, title: '', html: many(3, 1000000) },
      { sleep: async () => {} },
    );
    jest.useFakeTimers();
    const p = runPhoneCollect(d);
    await jest.runAllTimersAsync();
    const s = await p;
    jest.useRealTimers();
    expect(s.verify).toBe(true);
    expect(ingest.mock.calls.map((c) => c[0])).toEqual(['linkedin']);
    expect(s.bySite.linkedin.found).toBe(3);
  });

  it('LinkedIn 429 ile durunca Indeed sürer', async () => {
    const stopLinkedin = jest.fn(async () => {});
    const { d, ingest } = clockDeps((url) => (url.includes('indeed') ? indeedPage(url) : { url, status: 429, title: '', html: '' }), {
      sleep: async () => {},
      stopLinkedin,
      sources: async () =>
        PhoneSources.parse([
          { site: 'linkedin', urls: [LQ, LQ.replace('backend', 'java'), LQ.replace('backend', 'go')], max_per_url: 25 },
          { site: 'indeed', urls: [IA, IB], max_per_url: 30 },
        ]),
    });
    jest.useFakeTimers();
    const p = runPhoneCollect(d);
    await jest.runAllTimersAsync();
    const s = await p;
    jest.useRealTimers();
    expect(s.linkedinStop).toBe('rate_limited');
    expect(ingest.mock.calls.map((c) => c[0])).toEqual(['indeed']);
  });

  it('ayrıntı en çok 20, yalnız known_ids dışı; 24 saatlik pencerede 2. sayfa yok', async () => {
    const { d, load } = clockDeps((url) => (url.includes('/jobPosting/') ? { url, title: '', html: DETAIL } : { url, title: '', html: many(25, 1000000) }), {
      sleep: async () => {},
      sources: async () => PhoneSources.parse([{ site: 'linkedin', urls: [LQ], max_per_url: 25, known_ids: ['1000000', '1000001'] }]),
      sites: async () => SITES.filter((x) => x.site === 'linkedin'),
    });
    jest.useFakeTimers();
    const p = runPhoneCollect(d);
    await jest.runAllTimersAsync();
    await p;
    jest.useRealTimers();
    const urls = load.mock.calls.map((c) => c[0]);
    expect(urls.filter((u) => u.includes('seeMoreJobPostings'))).toEqual([LQ]);
    const det = urls.filter((u) => u.includes('/jobPosting/'));
    expect(det).toHaveLength(20);
    expect(det.some((u) => /\/100000[01]$/.test(u))).toBe(false);
  });

  it('2. sayfa: pencere 24 saatten uzunsa ve ilk sayfa doluysa', () => {
    expect(allowsSecondPage(LQ)).toBe(false);
    expect(allowsSecondPage(LQ.replace('r86400', 'r604800'))).toBe(true);
    expect(allowsSecondPage('https://x/search?keywords=a')).toBe(true);
  });

  it('bekleme aralıkları', () => {
    expect(QUERY_DELAY).toEqual([2000, 4000]);
    expect(DETAIL_DELAY).toEqual([1500, 3000]);
    expect(between(DETAIL_DELAY, () => 0)).toBe(1500);
    expect(between(QUERY_DELAY, () => 0.999)).toBeLessThan(4000);
  });

  it('LinkedIn ilerleme: liste sonrası toplam ayrıntıyla büyür', async () => {
    const progress = jest.fn();
    const { d } = clockDeps((url) => (url.includes('/jobPosting/') ? { url, title: '', html: DETAIL } : { url, title: '', html: many(3, 1000000) }), {
      sleep: async () => {},
      progress,
      sites: async () => SITES.filter((x) => x.site === 'linkedin'),
    });
    jest.useFakeTimers();
    const p = runPhoneCollect(d);
    await jest.runAllTimersAsync();
    await p;
    jest.useRealTimers();
    expect(progress.mock.calls).toEqual([
      ['linkedin', 0, 1],
      ['linkedin', 1, 1],
      ['linkedin', 2, 4],
      ['linkedin', 3, 4],
      ['linkedin', 4, 4],
    ]);
  });
});

describe('progressReporter', () => {
  it('site başına en sık 5 sn, son değer her zaman', () => {
    let t = 0;
    const post = jest.fn(async () => ({}));
    const rep = progressReporter(post, () => t);
    rep('linkedin', 0, 10);
    t = 1000;
    rep('linkedin', 1, 10);
    rep('indeed', 1, 5);
    t = 4999;
    rep('linkedin', 2, 10);
    t = 5000;
    rep('linkedin', 3, 10);
    t = 5100;
    rep('linkedin', 10, 10);
    expect(post.mock.calls).toEqual([
      ['linkedin', 0, 10],
      ['indeed', 1, 5],
      ['linkedin', 3, 10],
      ['linkedin', 10, 10],
    ]);
  });

  it('404 sonrası susar', async () => {
    let t = 0;
    const post = jest.fn(async () => Promise.reject({ status: 404 }));
    const rep = progressReporter(post, () => t, 5000, (e) => (e as { status: number }).status === 404);
    rep('linkedin', 0, 10);
    await new Promise((r) => setImmediate(r));
    t = 60_000;
    rep('linkedin', 5, 10);
    rep('indeed', 1, 2);
    expect(post).toHaveBeenCalledTimes(1);
  });
});
