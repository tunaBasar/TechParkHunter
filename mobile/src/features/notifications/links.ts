import { z } from 'zod';

/** Bildirim `url` alanı: yalnızca bilinen uygulama içi yollar kabul edilir. */
export const InAppUrl = z.union([
  z.string().regex(/^\/ilan\/[A-Za-z0-9_.:-]{1,128}$/),
  z.literal('/'),
  z.literal('/kuyruk'),
  z.literal('/bildirimler'),
  z.literal('/kaynaklar'),
]);
export type InAppUrl = z.infer<typeof InAppUrl>;

/** Eski sürümlerin yolları yeni ekrana düşer. */
const LEGACY: Record<string, InAppUrl> = { '/onay': '/kuyruk', '/platformlar': '/kaynaklar' };

/** Bildirim verisinden güvenli rota; geçersizse null. Sorgu/parça kısmı atılır. */
export function routeFor(data: unknown): InAppUrl | null {
  const raw = (data && typeof data === 'object' && 'url' in data ? (data as { url: unknown }).url : data) as unknown;
  if (typeof raw !== 'string') return null;
  const path = raw.trim().split(/[?#]/)[0].replace(/\/+$/, '') || raw;
  if (/^\/canli(\/|$)/.test(path)) return '/';
  if (LEGACY[path]) return LEGACY[path];
  const r = InAppUrl.safeParse(path);
  return r.success ? r.data : null;
}
