import { z } from 'zod';

/** Bildirim `url` alanı: yalnızca bilinen uygulama içi yollar kabul edilir. */
export const InAppUrl = z.union([
  z.string().regex(/^\/ilan\/[A-Za-z0-9_.:-]{1,128}$/),
  z.literal('/'),
  z.literal('/onay'),
  z.literal('/bildirimler'),
  z.literal('/platformlar'),
]);
export type InAppUrl = z.infer<typeof InAppUrl>;

/** Bildirim verisinden güvenli rota; geçersizse null. Sorgu/parça kısmı atılır. */
export function routeFor(data: unknown): InAppUrl | null {
  const raw = (data && typeof data === 'object' && 'url' in data ? (data as { url: unknown }).url : data) as unknown;
  if (typeof raw !== 'string') return null;
  const path = raw.trim().split(/[?#]/)[0].replace(/\/+$/, '') || raw;
  // Eski sürümlerin canlı ekran bağlantısı: ekran kalktı, Akış'a düşer.
  if (/^\/canli(\/|$)/.test(path)) return '/';
  const r = InAppUrl.safeParse(path);
  return r.success ? r.data : null;
}

/** "1.2.10" > "1.2.9". Sayısal olmayan parçalar 0 sayılır; "v" öneki ve -ek yok sayılır. */
export function compareVersions(a: string, b: string): number {
  const parts = (v: string) => v.trim().replace(/^v/i, '').split(/[-+]/)[0].split('.').map((x) => parseInt(x, 10) || 0);
  const pa = parts(a);
  const pb = parts(b);
  for (let i = 0; i < Math.max(pa.length, pb.length); i++) {
    const d = (pa[i] ?? 0) - (pb[i] ?? 0);
    if (d) return d > 0 ? 1 : -1;
  }
  return 0;
}

export function isNewer(server: string | null | undefined, local: string | null | undefined): boolean {
  if (!server) return false;
  if (!local) return true;
  return compareVersions(server, local) > 0;
}

/** Göreli APK adresini sunucu adresine göre mutlak yapar; mutlaksa dokunmaz. */
export function resolveApkUrl(url: string, server: string): string {
  const u = url.trim();
  if (/^https?:\/\//i.test(u)) return u;
  const base = server.trim().replace(/\/+$/, '');
  return `${base}${u.startsWith('/') ? '' : '/'}${u}`;
}
