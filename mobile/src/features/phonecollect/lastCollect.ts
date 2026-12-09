/**
 * Site başına son toplama kaydı ve LinkedIn günlük durdurma. Saf fonksiyonlar (birim testli);
 * saklama PhoneCollect'te yapılır.
 */
import type { SiteStatus } from '@/api/schemas';
import { ago } from '@/lib/format';
import { RATE_LIMIT_LOCK_MS, STOP_TEXT, dayKey, type StopReason } from './linkedin';
import type { CollectSummary } from './run';

export type SiteLast = { at: number; count: number };
export type LastMap = Record<string, SiteLast>;
/** `empty`: eski sürümlerin yazdığı kayıt, artık kilitlemez. */
export type LinkedinStop = { day: string; reason: StopReason | 'empty'; at?: number };

/** Toplama özetinden telefonun kendi kaydı: yalnız sayfası açılan siteler güncellenir. */
export function mergeLast(prev: LastMap, s: CollectSummary, now: number): LastMap {
  const out = { ...prev };
  for (const [site, c] of Object.entries(s.bySite)) out[site] = { at: now, count: c.found };
  return out;
}

export function stoppedToday(stop: LinkedinStop | null | undefined, now: number): boolean {
  if (!stop || stop.day !== dayKey(now)) return false;
  if (stop.reason !== 'rate_limited' && stop.reason !== 'verify') return false;
  if (stop.reason === 'rate_limited' && typeof stop.at === 'number' && now - stop.at >= RATE_LIMIT_LOCK_MS) return false;
  return true;
}

export function stopLine(stop: LinkedinStop | null | undefined, now: number): string | null {
  return stop && stoppedToday(stop, now) ? STOP_TEXT[stop.reason as StopReason] : null;
}

/** "Son toplama: 2 saat önce, 12 ilan". Sunucu kaydı öncelikli, yoksa telefonun kaydı. */
export function lastCollectText(st: Pick<SiteStatus, 'last_collect'> | undefined, local: SiteLast | undefined, now: Date = new Date()): string | null {
  const lc = st?.last_collect;
  let at: string | null = null;
  let n: number | null = null;
  if (lc?.at && !Number.isNaN(new Date(lc.at).getTime())) {
    at = lc.at;
    n = lc.count ?? lc.found ?? null;
  } else if (local?.at) {
    at = new Date(local.at).toISOString();
    n = local.count;
  }
  if (!at) return null;
  const when = ago(at, now);
  return n == null ? `Son toplama: ${when}` : `Son toplama: ${when}, ${n} ilan`;
}
