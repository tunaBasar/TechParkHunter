/**
 * Bildirimi okunabilecek iş uygulamaları. Paket adları Google Play sayfalarından doğrulandı
 * (play.google.com/store/apps/details?id=<paket>, 2026-12-09). Doğrulanamayan paket listeye konmaz.
 * Kullanıcı Ayarlar'da her birini açıp kapatır; seçim cihazda saklanır.
 */
import { getItem, setItem } from '@/lib/storage';

export type KnownApp = { package: string; name: string };

export const KNOWN_APPS: KnownApp[] = [
  { package: 'com.linkedin.android', name: 'LinkedIn' },
  { package: 'com.indeed.android.jobsearch', name: 'Indeed' },
  { package: 'com.kariyer.androidproject', name: 'Kariyer.net' },
  { package: 'com.youthall.app', name: 'Youthall' },
  { package: 'com.glassdoor.app', name: 'Glassdoor' },
];

export const DEFAULT_ALLOWED = KNOWN_APPS.map((a) => a.package);
export const ALLOWED_KEY = 'tph_notify_allowed';

export function appName(pkg: string): string {
  return KNOWN_APPS.find((a) => a.package === pkg)?.name ?? pkg;
}

/** Yalnız bilinen paketler kalır; bilinmeyen ya da tekrarlı girdi atılır. */
export function sanitizeAllowed(list: unknown): string[] {
  if (!Array.isArray(list)) return [...DEFAULT_ALLOWED];
  const known = new Set(DEFAULT_ALLOWED);
  return DEFAULT_ALLOWED.filter((p) => list.includes(p) && known.has(p));
}

export function toggleAllowed(list: string[], pkg: string, on: boolean): string[] {
  const set = new Set(list);
  if (on) set.add(pkg);
  else set.delete(pkg);
  return sanitizeAllowed([...set]);
}

export async function loadAllowed(): Promise<string[]> {
  const raw = await getItem(ALLOWED_KEY).catch(() => null);
  if (!raw) return [...DEFAULT_ALLOWED];
  try {
    return sanitizeAllowed(JSON.parse(raw));
  } catch {
    return [...DEFAULT_ALLOWED];
  }
}

export async function saveAllowed(list: string[]): Promise<void> {
  await setItem(ALLOWED_KEY, JSON.stringify(sanitizeAllowed(list)));
}
