/** Küçük tercihler tarayıcının localStorage'ında tutulur. */
export async function getItem(key: string): Promise<string | null> {
  return globalThis.localStorage?.getItem(key) ?? null;
}

export async function setItem(key: string, value: string | null): Promise<void> {
  if (value == null) globalThis.localStorage?.removeItem(key);
  else globalThis.localStorage?.setItem(key, value);
}

/** Geliştirme sunucusu (`expo start --web` ile ayrı köken). */
export const DEV_SERVER = 'http://localhost:8000';
/** Arayüzü sunan yerel arka uç; API tabanı aynı köken. */
export const DEFAULT_SERVER =
  typeof window !== 'undefined' && window.location?.origin?.startsWith('http') ? window.location.origin : DEV_SERVER;
/** Kurulum sihirbazı tamamlandı ya da atlandı. */
export const SETUP_KEY = 'tph_setup_done';
