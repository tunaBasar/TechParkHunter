import { Job, SearchPlan, type Settings } from '@/api/schemas';
import { REMOTE, cityChips, filterJobs, jobKind, workMode } from '../jobView';

const j = (o: Record<string, unknown>) => Job.parse({ id: String(Math.random()), ...o });

test('şehir çipleri kullanıcının plan ve ayarından gelir, tekrarsız, uzaktan hariç', () => {
  const plan = SearchPlan.parse({ keywords: [], places: [{ name: 'Eskişehir', mode: 'office' }, { name: 'Uzaktan', mode: 'remote' }, { name: 'Bursa', mode: 'any' }], levels: [] });
  const settings = { campaign_settings: { cities_office: ['bursa', 'Konya'], allow_remote: true, sector_filter: false, extra_keywords: [] } } as unknown as Settings;
  expect(cityChips(plan, settings)).toEqual(['Eskişehir', 'Bursa', 'Konya']);
  expect(cityChips(null, undefined)).toEqual([]);
});

test('arama başlık, firma ve konumda süzer; yer çipi şehir ya da Uzaktan', () => {
  const list = [
    j({ title: 'Backend Geliştirici', company: 'ACME', location: 'Eskişehir' }),
    j({ title: 'Frontend', company: 'Deniz Yazılım', location: 'Bursa' }),
    j({ title: 'Veri Analisti', company: 'Örnek', location: 'Türkiye', remote: true }),
  ];
  expect(filterJobs(list, 'deniz', null).map((x) => x.title)).toEqual(['Frontend']);
  expect(filterJobs(list, 'ESKİŞEHİR', null)).toHaveLength(1);
  expect(filterJobs(list, '', 'Bursa').map((x) => x.company)).toEqual(['Deniz Yazılım']);
  expect(filterJobs(list, '', REMOTE).map((x) => x.title)).toEqual(['Veri Analisti']);
  expect(filterJobs(list, '', null)).toHaveLength(3);
});

test('çalışma şekli ve tür', () => {
  expect(workMode(j({ location: 'Ankara (Hybrid)' }))).toBe('Hibrit');
  expect(workMode(j({ remote: true }))).toBe('Uzaktan');
  expect(workMode(j({ location: 'Ankara' }))).toBeNull();
  expect(jobKind(j({ title: 'Software Intern' }))).toBe('Staj');
  expect(jobKind(j({ tags: ['Full-time'] }))).toBe('Tam zamanlı');
});
