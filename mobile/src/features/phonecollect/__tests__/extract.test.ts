import { describe, expect, it } from '@jest/globals';
import fs from 'node:fs';
import path from 'node:path';
import { IngestJob } from '@/api/schemas';
import { decodeEntities, dueForCollect, extractIndeed, fromDom, humanDelay, isVerificationPage, mergeJobs, COLLECT_INTERVAL_MS } from '../extract';

const fx = (n: string) => fs.readFileSync(path.join(__dirname, 'fixtures', n), 'utf8');
const URL = 'https://tr.indeed.com/jobs?q=yaz%C4%B1l%C4%B1m&l=Ankara&sort=date';

describe('extractIndeed', () => {
  it('sayfa içi JSON varsa onu kullanır (DOM başlığı değil)', () => {
    const r = extractIndeed(URL, 'Yazılım İş İlanları', fx('indeed_mosaic.html'));
    expect(r.kind).toBe('jobs');
    if (r.kind !== 'jobs') return;
    expect(r.via).toBe('json');
    expect(r.jobs).toEqual([
      {
        external_id: 'aaaa1111bbbb2222',
        title: 'Junior Backend Geliştirici',
        company: 'Örnek Teknoloji A.Ş.',
        location: 'Çankaya, Ankara',
        url: 'https://tr.indeed.com/viewjob?jk=aaaa1111bbbb2222',
        description: 'Python ve {FastAPI} deneyimi',
        posted_at: new Date(1764979200000).toISOString(),
      },
      { external_id: 'cccc3333dddd4444', title: 'Stajyer Yazılım Mühendisi', company: 'Deneme Yazılım', location: 'Ankara', url: 'https://tr.indeed.com/viewjob?jk=cccc3333dddd4444' },
    ]);
    for (const j of r.jobs) expect(IngestJob.safeParse(j).success).toBe(true);
  });

  it('JSON yoksa kartlardan çıkarır, tekrarı atar', () => {
    const r = extractIndeed(URL, 'Yazılım', fx('indeed_dom.html'));
    expect(r).toEqual({
      kind: 'jobs',
      via: 'dom',
      jobs: [
        { external_id: '1234abcd5678ef90', title: 'Frontend Geliştirici & React', company: 'Kurgu Bilişim Ltd.', location: 'Teknokent, Ankara', url: 'https://tr.indeed.com/viewjob?jk=1234abcd5678ef90' },
        { external_id: '0f0f0f0f0f0f0f0f', title: 'Veri Analisti', company: 'Hayali Veri A.Ş.', url: 'https://tr.indeed.com/viewjob?jk=0f0f0f0f0f0f0f0f' },
      ],
    });
  });

  it('max_per_url sınırı', () => {
    const r = extractIndeed(URL, '', fx('indeed_dom.html'), 1);
    expect(r.kind === 'jobs' && r.jobs.length).toBe(1);
  });

  it('doğrulama sayfasını tanır', () => {
    expect(extractIndeed(URL, 'Ek Doğrulama Gerekiyor - Indeed', fx('indeed_verify.html'))).toEqual({ kind: 'verify' });
    expect(isVerificationPage('Just a moment...', '')).toBe(true);
    expect(isVerificationPage('', fx('indeed_verify.html'))).toBe(true);
    expect(isVerificationPage('İlanlar', fx('indeed_dom.html'))).toBe(false);
  });

  it('boş sayfa boş liste', () => {
    expect(fromDom('<html></html>', 'https://tr.indeed.com')).toEqual([]);
  });
});

describe('yardımcılar', () => {
  it('decodeEntities', () => expect(decodeEntities('A &amp; B &#39;x&#x27; &ccedil;')).toBe("A & B 'x' &ccedil;"));
  it('mergeJobs tekrarı atar, 200 sınırı', () => {
    const mk = (i: number) => ({ external_id: `id${i}`, title: 't', company: '', url: 'https://tr.indeed.com/viewjob?jk=1' });
    expect(mergeJobs([[mk(1), mk(2)], [mk(2), mk(3)]]).map((j) => j.external_id)).toEqual(['id1', 'id2', 'id3']);
    expect(mergeJobs([Array.from({ length: 250 }, (_, i) => mk(i))]).length).toBe(200);
  });
  it('6 saat kuralı', () => {
    expect(dueForCollect(null, 1000)).toBe(true);
    expect(dueForCollect(1000, 1000 + COLLECT_INTERVAL_MS - 1)).toBe(false);
    expect(dueForCollect(1000, 1000 + COLLECT_INTERVAL_MS)).toBe(true);
  });
  it('insan hızı 4-8 sn', () => {
    expect(humanDelay(() => 0)).toBe(4000);
    expect(humanDelay(() => 0.999)).toBeLessThan(8000);
  });
});
