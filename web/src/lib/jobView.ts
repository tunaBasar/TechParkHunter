/** İlan kartı ve Bugün süzgeci için saf yardımcılar. Şehirler gömülmez, kullanıcının planından ve ayarlarından gelir. */
import type { Job, SearchPlan, Settings } from '@/api/schemas';

export type WorkMode = 'Uzaktan' | 'Hibrit' | 'Ofis';
export type JobKind = 'Staj' | 'Tam zamanlı' | 'Yarı zamanlı';

type Src = Pick<Job, 'title' | 'location' | 'tags' | 'remote'>;
const hay = (j: Src) => {
  const s = [j.title, j.location, ...(j.tags ?? [])].filter(Boolean).join(' ');
  // Türkçe ve İngilizce küçük harf birlikte: "Intern" tr'de "ıntern" olur.
  return `${s.toLocaleLowerCase('tr')} ${s.toLowerCase()}`;
};

export function workMode(j: Src): WorkMode | null {
  const t = hay(j);
  if (/hibrit|hybrid/.test(t)) return 'Hibrit';
  if (j.remote === true || /uzaktan|remote|evden/.test(t)) return 'Uzaktan';
  if (/ofis|on-?site|yerinde|in-?office/.test(t)) return 'Ofis';
  return null;
}

export function jobKind(j: Src): JobKind | null {
  const t = hay(j);
  if (/stajyer|\bstaj|intern/.test(t)) return 'Staj';
  if (/yarı zamanlı|part[- ]?time/.test(t)) return 'Yarı zamanlı';
  if (/tam zamanlı|full[- ]?time/.test(t)) return 'Tam zamanlı';
  return null;
}

export const salaryText = (j: Pick<Job, 'salary'>) => (j.salary ?? '').trim();

const norm = (s: string) => s.trim().toLocaleLowerCase('tr');

/** Şehir çipleri: arama planındaki uzaktan olmayan yerler ve kampanya ofis şehirleri, sırayla ve tekrarsız. */
export function cityChips(plan: SearchPlan | null | undefined, settings: Settings | null | undefined): string[] {
  const out: string[] = [];
  const seen = new Set<string>();
  const add = (n: string) => {
    const name = n.trim();
    const k = norm(name);
    if (!name || seen.has(k) || /^(uzaktan|remote|türkiye|turkey|her yer)$/.test(k)) return;
    seen.add(k);
    out.push(name);
  };
  plan?.places?.filter((p) => p.mode !== 'remote').forEach((p) => add(p.name));
  settings?.campaign_settings?.cities_office?.forEach(add);
  return out;
}

export const REMOTE = 'Uzaktan';

/** Yerel süzme: arama başlık, firma ve konumda; yer çipi şehir adı ya da Uzaktan. */
export function filterJobs<T extends Job>(jobs: T[], query: string, place: string | null): T[] {
  const q = norm(query);
  const p = place ? norm(place) : '';
  return jobs.filter((j) => {
    if (q && !norm(`${j.title ?? ''} ${j.company ?? ''} ${j.location ?? ''}`).includes(q)) return false;
    if (!place) return true;
    if (place === REMOTE) return workMode(j) === 'Uzaktan';
    return norm(j.location ?? '').includes(p);
  });
}
