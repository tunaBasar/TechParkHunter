/** Token, sunucu adresi ve küçük tercihler tarayıcının localStorage'ında tutulur. */
export async function getItem(key: string): Promise<string | null> {
  return globalThis.localStorage?.getItem(key) ?? null;
}

export async function setItem(key: string, value: string | null): Promise<void> {
  if (value == null) globalThis.localStorage?.removeItem(key);
  else globalThis.localStorage?.setItem(key, value);
}

export const KEYS = { token: 'tph_token', server: 'tph_server', user: 'tph_user' } as const;
/** Geliştirme sunucusu (`expo start --web` ile ayrı köken). */
export const DEV_SERVER = 'http://localhost:8000';
/** Arayüzü sunan sunucunun kendisiyle konuşur (aynı köken). */
export const DEFAULT_SERVER =
  typeof window !== 'undefined' && window.location?.origin?.startsWith('http') ? window.location.origin : DEV_SERVER;

export function normalizeServer(input: string): string {
  let s = input.trim().replace(/\/+$/, '');
  if (s && !/^https?:\/\//i.test(s)) s = `https://${s}`;
  return s;
}
