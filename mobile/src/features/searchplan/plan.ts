/** Arama planı metinleri ve düzenleme dönüşümleri. Saf fonksiyonlar (birim testli). */
import type { PlaceMode, PlanLevel, SearchPlan, SearchPlanInput } from '@/api/schemas';

export const LEVEL_LABEL: Record<PlanLevel, string> = { intern: 'staj', entry: 'yeni mezun', junior: 'junior' };
export const MODE_LABEL: Record<PlaceMode, string> = { office: 'ofis', remote: 'uzaktan', any: 'fark etmez' };
export const DAY_OPTIONS = [1, 3, 7, 14, 30];

export const NO_PLAN_TEXT = "Arama planı yok. Claude'a hazırlat";
export const STALE_TEXT = "Arama Profili değişti, plan eski. Claude'a yeniden hazırlat.";
export const NEED_PROVIDER_TEXT = "Önce Claude'u bağla";

const cap = (s: string) => (s ? s[0].toLocaleUpperCase('tr-TR') + s.slice(1) : s);

/** "a, b ve c" */
export function joinTr(items: string[]): string {
  if (items.length <= 1) return items.join('');
  return `${items.slice(0, -1).join(', ')} ve ${items[items.length - 1]}`;
}

export function hasPlan(p: SearchPlan | null | undefined): p is SearchPlan {
  return !!p && p.keywords.length > 0;
}

/** Yerler: ofis ve fark etmez adıyla, uzaktan "uzaktan" olarak bir kez. */
export function placesText(places: SearchPlan['places']): string[] {
  const out: string[] = [];
  for (const p of places) {
    const t = p.mode === 'remote' ? 'uzaktan' : p.name;
    if (t && !out.includes(t)) out.push(t);
  }
  return out;
}

/** "Aranıyor: Backend, Java, Go. İzmir, Isparta, uzaktan. Yeni mezun ve junior." */
export function planSummary(p: SearchPlan): string {
  const parts = [`Aranıyor: ${p.keywords.join(', ')}.`];
  const pl = placesText(p.places);
  if (pl.length) parts.push(`${pl.join(', ')}.`);
  const lv = p.levels.map((l) => LEVEL_LABEL[l]);
  if (lv.length) parts.push(`${cap(joinTr(lv))}.`);
  return parts.join(' ');
}

/** Virgül ya da satırla ayrılmış anahtar kelimeler; tekrarlar ve boşlar atılır. */
export function parseKeywords(text: string): string[] {
  const out: string[] = [];
  for (const raw of text.split(/[,\n]/)) {
    const k = raw.replace(/\s+/g, ' ').trim();
    if (k && !out.some((x) => x.toLocaleLowerCase('tr-TR') === k.toLocaleLowerCase('tr-TR'))) out.push(k);
  }
  return out;
}

export function toInput(p: SearchPlan | null | undefined): SearchPlanInput {
  return {
    keywords: p?.keywords ?? [],
    places: p?.places ?? [],
    levels: p?.levels ?? [],
    posted_within_days: p?.posted_within_days ?? 7,
  };
}

/** Kaydetmeden önce: boş adlı ofis yerleri atılır. Hata metni ya da null. */
export function validateInput(p: SearchPlanInput): string | null {
  if (!p.keywords.length) return 'En az bir anahtar kelime gerekli.';
  if (p.places.some((x) => !x.name.trim() && x.mode !== 'remote')) return 'Yer adı boş olamaz. Yalnız uzaktan için boş bırakılabilir.';
  return null;
}
