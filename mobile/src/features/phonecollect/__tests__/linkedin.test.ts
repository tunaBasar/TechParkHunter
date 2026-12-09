import { describe, expect, it, jest } from '@jest/globals';
import fs from 'node:fs';
import path from 'node:path';
import { LiveSites, PhoneSources } from '@/api/schemas';
import {
  DEFAULT_DETAIL_TEMPLATE,
  detailUrl,
  extractLinkedinList,
  idFromHref,
  isEmptyBody,
  parseLinkedinDetail,
  parseLinkedinList,
  planQueries,
  stopReason,
  toGuestListUrl,
  withStart,
} from '../linkedin';
import { linkedinAllEmpty, runPhoneCollect, summaryText, type CollectDeps } from '../run';
import { lastCollectText, mergeLast, stopLine, stoppedToday } from '../lastCollect';

// Gerçek LinkedIn jobs-guest yanıtları (2026-12-09, herkese açık adres, giriş yok). Kısaltıldı, kişi bloğu çıkarıldı.
const fx = (n: string) => fs.readFileSync(path.join(__dirname, 'fixtures', n), 'utf8');
const LIST = fx('linkedin_list.html');
const DETAIL = fx('linkedin_detail.html');

describe('LinkedIn liste ayrıştırıcı (gerçek fixture)', () => {
  it('kartlardan başlık, şirket, konum, kimlik, tarih', () => {
    const jobs = parseLinkedinList(LIST);
    expect(jobs.length).toBe(5);
    expect(jobs[0]).toEqual({
      external_id: '4122793734',
      title: 'Senior Backend Developer',
      company: 'Jotform',
      location: 'Ankara, Türkiye',
      url: 'https://www.linkedin.com/jobs/view/4122793734',
      posted_at: '2026-12-02T00:00:00.000Z',
    });
    for (const j of jobs) {
      expect(j.external_id).toMatch(/^\d+$/);
      expect(j.title).not.toMatch(/[<>]/);
      expect(j.url).toBe(`https://www.linkedin.com/jobs/view/${j.external_id}`);
    }
    expect(new Set(jobs.map((j) => j.external_id)).size).toBe(5);
  });
  it('sınır ve urn yoksa bağlantıdan kimlik', () => {
    expect(parseLinkedinList(LIST, 2)).toHaveLength(2);
    const noUrn = LIST.replace(/data-entity-urn="[^"]*"/g, '');
    expect(parseLinkedinList(noUrn)[0].external_id).toBe('4122793734');
    expect(idFromHref('https://tr.linkedin.com/jobs/view/senior-backend-developer-at-jotform-4122793734?position=1&amp;pageNum=0')).toBe('4122793734');
    expect(idFromHref('https://www.linkedin.com/jobs/search?currentJobId=4122793734')).toBe('4122793734');
    expect(idFromHref('https://www.linkedin.com/company/jotform')).toBe('');
  });
  it('boş gövde ve doğrulama', () => {
    expect(extractLinkedinList({ url: 'u', html: '<html><head></head><body></body></html>' })).toEqual({ kind: 'empty' });
    expect(isEmptyBody(LIST)).toBe(false);
    expect(extractLinkedinList({ url: 'https://www.linkedin.com/authwall?trk=x', html: '<body>Sign in</body>' })).toEqual({ kind: 'stop', reason: 'verify' });
    expect(extractLinkedinList({ url: 'u', title: 'Security Verification | LinkedIn', html: '<body>x</body>' })).toEqual({ kind: 'stop', reason: 'verify' });
    expect(stopReason({ status: 429 })).toBeNull();
    expect(stopReason({ status: 999 })).toBe('rate_limited');
    expect(stopReason({ url: 'https://www.linkedin.com/jobs-guest/x', html: LIST })).toBeNull();
    expect(stopReason({ url: 'https://www.linkedin.com/jobs-guest/x', html: DETAIL })).toBeNull();
  });
});

describe('LinkedIn ayrıntı ayrıştırıcı (gerçek fixture)', () => {
  it('açıklama metni, paragraf korunur, HTML yok', () => {
    const d = parseLinkedinDetail(DETAIL);
    expect(d).not.toBeNull();
    expect(d!.description.startsWith('ABOUT Jotform')).toBe(true);
    expect(d!.description).toContain('\n');
    expect(d!.description).not.toMatch(/<[a-z/]/i);
    expect(d!.description).not.toMatch(/Seniority level|Show more|Show less/);
    expect(d!.description.length).toBeGreaterThan(500);
  });
  it('açıklama yoksa null', () => {
    expect(parseLinkedinDetail('<body><p>yok</p></body>')).toBeNull();
  });
});

describe('adresler', () => {
  it('guest adresine çevirme, sayfa ve sorgu grupları', () => {
    expect(toGuestListUrl('https://www.linkedin.com/jobs/search?keywords=go&location=Izmir')).toBe(
      'https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search?keywords=go&location=Izmir',
    );
    const a = 'https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search?keywords=go&start=0';
    expect(withStart(a, 10)).toBe(a.replace('start=0', 'start=10'));
    expect(withStart('https://x/s?keywords=go', 10)).toBe('https://x/s?keywords=go&start=10');
    // Aynı sorgunun 3 sayfası verilse de en çok 2'si.
    const g = planQueries([withStart(a, 20), a, withStart(a, 10), a.replace('go', 'java')]);
    expect(g).toEqual([[a, withStart(a, 10)], [a.replace('go', 'java')]]);
    expect(detailUrl(null, '123')).toBe(DEFAULT_DETAIL_TEMPLATE.replace('{id}', '123'));
    expect(detailUrl('https://x/{id}/d', '42')).toBe('https://x/42/d');
  });
});

const SITES = LiveSites.parse([
  { site: 'linkedin', label: 'LinkedIn', login_url: 'https://www.linkedin.com/login', server_reachable: false, phone_collect: true, check: 'phone' },
]);
const Q1 = 'https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search?keywords=backend&location=Izmir&start=0';
const Q2 = 'https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search?keywords=java&location=Izmir&start=0';

function many(n: number, base: number): string {
  // Fixture'daki ilk kartı n kez farklı kimlikle çoğaltır (sayfa 10 kart).
  const card = LIST.split('<li>')[1].split('</li>')[0];
  return `<html><body>${Array.from({ length: n }, (_, i) => `<li>${card.replace(/4122793734/g, String(base + i))}</li>`).join('')}</body></html>`;
}

function deps(handler: (url: string) => Record<string, unknown> | null, over: Partial<CollectDeps> = {}) {
  const ingest = jest.fn(async (_s: string, jobs: unknown[]) => ({ received: jobs.length, created: jobs.length, updated: 0, skipped: 0 }));
  const sleep = jest.fn(async (_ms: number) => {});
  const load = jest.fn(async (url: string) => handler(url));
  const stopLinkedin = jest.fn(async (_r: string) => {});
  const d: CollectDeps = {
    sites: async () => SITES,
    sources: async () => PhoneSources.parse([{ site: 'linkedin', urls: [Q1, Q2], max_per_url: 20, detail_url_template: DEFAULT_DETAIL_TEMPLATE }]),
    load,
    ingest: ingest as CollectDeps['ingest'],
    sleep,
    delay: () => 5000,
    stopLinkedin,
    ...over,
  };
  return { d, ingest, sleep, load, stopLinkedin };
}

describe('runPhoneCollect LinkedIn', () => {
  it('sorgu başına 2 sayfa, toplam 30 ayrıntı, her istek arası bekleme, tek ingest', async () => {
    const { d, ingest, sleep, load } = deps((url) => {
      if (url.includes('/jobPosting/')) return { url, title: '', html: DETAIL };
      const base = url.includes('java') ? 2000000 : 1000000;
      return { url, title: '', html: many(10, base + Number(/start=(\d+)/.exec(url)![1])) };
    });
    const s = await runPhoneCollect(d);
    const urls = load.mock.calls.map((c) => c[0]);
    const lists = urls.filter((u) => u.includes('seeMoreJobPostings'));
    const details = urls.filter((u) => u.includes('/jobPosting/'));
    expect(lists).toEqual([Q1, Q1.replace('start=0', 'start=10'), Q2, Q2.replace('start=0', 'start=10')]);
    expect(details).toHaveLength(30);
    expect(sleep).toHaveBeenCalledTimes(urls.length - 1);
    expect(ingest).toHaveBeenCalledTimes(1);
    expect(ingest.mock.calls[0][0]).toBe('linkedin');
    const jobs = ingest.mock.calls[0][1] as { description?: string; url: string }[];
    expect(jobs).toHaveLength(40);
    expect(jobs.filter((j) => j.description)).toHaveLength(30);
    expect(s.bySite.linkedin).toEqual({ found: 40, created: 40, updated: 0 });
    expect(s.linkedinStop).toBeUndefined();
  });

  it('known_ids: bilinen ilana ayrıntı isteği yok, sınır yenilere harcanır, liste yine gönderilir', async () => {
    const page = (url: string) => {
      if (url.includes('/jobPosting/')) return { url, title: '', html: DETAIL };
      const base = url.includes('java') ? 2000000 : 1000000;
      return { url, title: '', html: many(10, base + Number(/start=(\d+)/.exec(url)![1])) };
    };
    const known = Array.from({ length: 20 }, (_, i) => String(1000000 + i));
    const { d, ingest, load } = deps(page, {
      sources: async () => PhoneSources.parse([{ site: 'linkedin', urls: [Q1, Q2], max_per_url: 20, detail_url_template: DEFAULT_DETAIL_TEMPLATE, known_ids: known }]),
    });
    await runPhoneCollect(d);
    const details = load.mock.calls.map((c) => c[0]).filter((u) => u.includes('/jobPosting/'));
    expect(details).toHaveLength(20);
    expect(details.some((u) => known.some((k) => u.endsWith(`/${k}`)))).toBe(false);
    const jobs = ingest.mock.calls[0][1] as { external_id: string; description?: string }[];
    expect(jobs).toHaveLength(40);
    expect(jobs.filter((j) => known.includes(j.external_id)).every((j) => !j.description)).toBe(true);
    expect(jobs.filter((j) => !known.includes(j.external_id) && j.description)).toHaveLength(20);
  });

  it('known_ids yok ya da null: eski davranış, ilk 30 ilana ayrıntı', async () => {
    const page = (url: string) => {
      if (url.includes('/jobPosting/')) return { url, title: '', html: DETAIL };
      const base = url.includes('java') ? 2000000 : 1000000;
      return { url, title: '', html: many(10, base + Number(/start=(\d+)/.exec(url)![1])) };
    };
    const { d, load } = deps(page, {
      sources: async () => PhoneSources.parse([{ site: 'linkedin', urls: [Q1, Q2], max_per_url: 20, detail_url_template: DEFAULT_DETAIL_TEMPLATE, known_ids: null }]),
    });
    await runPhoneCollect(d);
    const details = load.mock.calls.map((c) => c[0]).filter((u) => u.includes('/jobPosting/'));
    expect(details).toHaveLength(30);
    expect(details[0]).toContain('/1000000');
  });

  it('az sonuçta ikinci sayfa istenmez', async () => {
    const { d, load } = deps((url) => (url.includes('/jobPosting/') ? { url, title: '', html: DETAIL } : { url, title: '', html: LIST }));
    await runPhoneCollect(d);
    const lists = load.mock.calls.map((c) => c[0]).filter((u) => u.includes('seeMoreJobPostings'));
    expect(lists).toEqual([Q1, Q2]);
  });

  it('999 yanıtta durur, o güne yazar, eldekini gönderir', async () => {
    const { d, ingest, load, stopLinkedin } = deps((url) => (url === Q1 ? { url, title: '', html: LIST } : { url, status: 999 }));
    const s = await runPhoneCollect(d);
    expect(stopLinkedin).toHaveBeenCalledTimes(1);
    expect(s.linkedinStop).toBe('rate_limited');
    expect(load).toHaveBeenCalledTimes(2);
    expect(ingest).toHaveBeenCalledTimes(1);
    expect(summaryText(s)).toContain('bugünlük toplama durdu');
  });

  it('boş sonuçlu sorgu atlanır, sonraki sorgular toplanır, kilit yok', async () => {
    const EMPTY = '<html><head></head><body></body></html>';
    const { d, ingest, load, stopLinkedin } = deps((url) => (url === Q1 ? { url, title: '', html: EMPTY } : url.includes('/jobPosting/') ? { url, title: '', html: DETAIL } : { url, title: '', html: LIST }));
    const s = await runPhoneCollect(d);
    expect(stopLinkedin).not.toHaveBeenCalled();
    expect(s.linkedinStop).toBeUndefined();
    expect(load.mock.calls.filter((c) => c[0] === Q1)).toHaveLength(2);
    expect(load.mock.calls.filter((c) => c[0] === Q2)).toHaveLength(1);
    expect(s.linkedinQueries).toBe(2);
    expect(s.linkedinEmpty).toBe(1);
    expect(ingest).toHaveBeenCalledTimes(1);
    expect((ingest.mock.calls[0][1] as unknown[]).length).toBe(5);
    expect(summaryText(s)).not.toContain('durdu');
  });

  it('bütün sorgular boşsa tek satır', async () => {
    const { d, ingest, stopLinkedin } = deps((url) => ({ url, title: '', html: '<html><body></body></html>' }));
    const s = await runPhoneCollect(d);
    expect(stopLinkedin).not.toHaveBeenCalled();
    expect(ingest).not.toHaveBeenCalled();
    expect(linkedinAllEmpty(s)).toBe(true);
    expect(summaryText(s)).toBe('Telefondan yeni ilan bulunamadı. LinkedIn bu aramalarda ilan bulamadı.');
  });

  it('ayrıntıda doğrulama görülünce durur', async () => {
    const { d, load, stopLinkedin } = deps((url) =>
      url.includes('/jobPosting/') ? { url: 'https://www.linkedin.com/authwall?x', title: 'Sign Up | LinkedIn', html: '<body>x</body>' } : { url, title: '', html: LIST },
    );
    const s = await runPhoneCollect(d);
    expect(s.linkedinStop).toBe('verify');
    expect(stopLinkedin).toHaveBeenCalledWith('verify');
    expect(load.mock.calls.filter((c) => c[0].includes('/jobPosting/'))).toHaveLength(1);
  });

  it('bugün durdurulduysa hiç açmaz', async () => {
    const { d, load } = deps(() => null, { linkedinStopped: async () => true });
    await runPhoneCollect(d);
    expect(load).not.toHaveBeenCalled();
  });
});

describe('LinkedIn 429 dayanıklılığı', () => {
  const isList = (u: string) => u.includes('seeMoreJobPostings');
  const q = (n: number) => `https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search?keywords=k${n}&start=0`;
  const many3 = (over: Partial<CollectDeps> = {}) => ({ sources: async () => PhoneSources.parse([{ site: 'linkedin', urls: [q(1), q(2), q(3), q(4)], max_per_url: 20 }]), ...over });

  it('aralıklı 429 sonrası 200 ile ilanlar toplanır', async () => {
    let n = 0;
    const { d, ingest, sleep, stopLinkedin } = deps((url) => (url === Q1 && n++ < 2 ? { url, status: 429, title: '', html: '<html><body>x</body></html>' } : url.includes('/jobPosting/') ? { url, title: '', html: DETAIL } : { url, title: '', html: LIST }));
    const s = await runPhoneCollect(d);
    expect(s.linkedinStop).toBeUndefined();
    expect(stopLinkedin).not.toHaveBeenCalled();
    expect(ingest).toHaveBeenCalledTimes(1);
    const waits = sleep.mock.calls.map((c) => c[0]).filter((ms) => ms !== 5000);
    expect(waits).toHaveLength(2);
    for (const w of waits) expect(w >= 5000 && w <= 12000).toBe(true);
  });

  it('3 denemede de 429 veren adres atlanır, diğerleri sürer', async () => {
    const { d, load, ingest, stopLinkedin } = deps((url) => (url === Q1 ? { url, status: 429, title: '', html: '' } : url.includes('/jobPosting/') ? { url, title: '', html: DETAIL } : { url, title: '', html: LIST }));
    const s = await runPhoneCollect(d);
    expect(load.mock.calls.filter((c) => c[0] === Q1)).toHaveLength(3);
    expect(s.failed).toBe(1);
    expect(s.linkedinStop).toBeUndefined();
    expect(stopLinkedin).not.toHaveBeenCalled();
    expect(ingest).toHaveBeenCalledTimes(1);
  });

  it('ardışık 3 adres atlanırsa rate_limited ile günlük durdurur', async () => {
    const { d, load, stopLinkedin } = deps((url) => ({ url, status: 429, title: '', html: '' }), many3());
    const s = await runPhoneCollect(d);
    expect(s.linkedinStop).toBe('rate_limited');
    expect(stopLinkedin).toHaveBeenCalledWith('rate_limited');
    expect(load).toHaveBeenCalledTimes(9);
    expect(s.failed).toBe(3);
  });

  it('araya giren 200 ardışık sayacı sıfırlar', async () => {
    const { d, stopLinkedin, ingest } = deps((url) => (url === q(3) ? { url, title: '', html: LIST } : isList(url) ? { url, status: 429, title: '', html: '' } : { url, title: '', html: DETAIL }), many3());
    const s = await runPhoneCollect(d);
    expect(s.linkedinStop).toBeUndefined();
    expect(stopLinkedin).not.toHaveBeenCalled();
    expect(s.failed).toBe(3);
    expect(ingest).toHaveBeenCalledTimes(1);
  });

  it('999 anında durdurur', async () => {
    const { d, load, stopLinkedin } = deps((url) => ({ url, status: 999, title: '', html: '' }));
    const s = await runPhoneCollect(d);
    expect(load).toHaveBeenCalledTimes(1);
    expect(stopLinkedin).toHaveBeenCalledWith('rate_limited');
    expect(s.linkedinStop).toBe('rate_limited');
  });

  it('ayrıntı 429: ilan açıklamasız kalır, devam eder; ardışık 3 ayrıntıda bırakır ama ingest eder', async () => {
    const { d, load, ingest, stopLinkedin } = deps((url) => (url.includes('/jobPosting/') ? { url, status: 429, title: '', html: '' } : { url, title: '', html: LIST }));
    const s = await runPhoneCollect(d);
    expect(s.linkedinStop).toBeUndefined();
    expect(stopLinkedin).not.toHaveBeenCalled();
    expect(load.mock.calls.filter((c) => c[0].includes('/jobPosting/'))).toHaveLength(9);
    expect(ingest).toHaveBeenCalledTimes(1);
    expect((ingest.mock.calls[0][1] as { description?: string }[]).some((j) => j.description)).toBe(false);
  });

  it('ilk sayfada boş gövde bir kez yeniden denenir', async () => {
    let n = 0;
    const { d, load, stopLinkedin, ingest } = deps((url) => (url === Q1 && n++ === 0 ? { url, title: '', html: '<html><body></body></html>' } : url.includes('/jobPosting/') ? { url, title: '', html: DETAIL } : { url, title: '', html: LIST }));
    const s = await runPhoneCollect(d);
    expect(load.mock.calls.filter((c) => c[0] === Q1)).toHaveLength(2);
    expect(s.linkedinStop).toBeUndefined();
    expect(stopLinkedin).not.toHaveBeenCalled();
    expect(ingest).toHaveBeenCalledTimes(1);
  });

  it('rate_limited kilidi 2 saat sonra açılır, verify gün sonuna kadar kalır', () => {
    const t = new Date(2026, 11, 9, 15).getTime();
    expect(stoppedToday({ day: '2026-12-09', reason: 'rate_limited', at: t - 3600_000 }, t)).toBe(true);
    expect(stoppedToday({ day: '2026-12-09', reason: 'rate_limited', at: t - 2 * 3600_000 }, t)).toBe(false);
    expect(stoppedToday({ day: '2026-12-09', reason: 'verify', at: t - 5 * 3600_000 }, t)).toBe(true);
    expect(stoppedToday({ day: '2026-12-09', reason: 'rate_limited' }, t)).toBe(true);
  });

  it('cihazda kalmış bugünkü empty kaydı kilitlemez', async () => {
    const t = new Date(2026, 11, 9, 15).getTime();
    const old = { day: '2026-12-09', reason: 'empty' as const, at: t - 60_000 };
    expect(stoppedToday(old, t)).toBe(false);
    expect(stopLine(old, t)).toBeNull();
    const { d, load } = deps((url) => (url.includes('/jobPosting/') ? { url, title: '', html: DETAIL } : { url, title: '', html: LIST }), { linkedinStopped: async () => stoppedToday(old, t) });
    await runPhoneCollect(d);
    expect(load.mock.calls.filter((c) => c[0] === Q1 || c[0] === Q2)).toHaveLength(2);
  });
});

describe('son toplama ve durdurma metinleri', () => {
  const now = new Date('2026-12-09T12:00:00Z');
  it('sunucu kaydı öncelikli, yoksa telefon', () => {
    expect(lastCollectText({ last_collect: { at: '2026-12-09T10:00:00Z', count: 12 } }, { at: now.getTime(), count: 3 }, now)).toBe('Son toplama: 2 saat önce, 12 ilan');
    expect(lastCollectText({ last_collect: null }, { at: now.getTime() - 3 * 3600_000, count: 3 }, now)).toBe('Son toplama: 3 saat önce, 3 ilan');
    expect(lastCollectText(undefined, undefined, now)).toBeNull();
  });
  it('mergeLast ve günlük durdurma', () => {
    const m = mergeLast({ indeed: { at: 1, count: 1 } }, { pages: 1, found: 5, created: 5, updated: 0, verify: false, failed: 0, bySite: { linkedin: { found: 5, created: 5, updated: 0 } } }, 99);
    expect(m).toEqual({ indeed: { at: 1, count: 1 }, linkedin: { at: 99, count: 5 } });
    const t = new Date(2026, 11, 9, 15).getTime();
    expect(stoppedToday({ day: '2026-12-09', reason: 'rate_limited' }, t)).toBe(true);
    expect(stoppedToday({ day: '2026-12-08', reason: 'rate_limited' }, t)).toBe(false);
    expect(stopLine({ day: '2026-12-09', reason: 'verify' }, t)).toBe('LinkedIn doğrulama istedi, bugünlük toplama durdu.');
    expect(stopLine(null, t)).toBeNull();
  });
});
