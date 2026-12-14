/**
 * WebView çerez deposu (Android CookieManager; @preeternal/react-native-cookie-manager,
 * @react-native-cookies/cookies'in Yeni Mimari halefi). Android'de WebView ve yerel taraf tek
 * depoyu paylaşır; get(url) HttpOnly çerezleri de döndürür. Değerler loglanmaz.
 */
import CookieManager from '@preeternal/react-native-cookie-manager';
import type { CookieJar } from './cookies';

export const cookiesSupported = true;

export async function readCookies(urls: string[]): Promise<{ url: string; jar: CookieJar }[]> {
  await CookieManager.flush().catch(() => {});
  const out: { url: string; jar: CookieJar }[] = [];
  for (const url of urls) out.push({ url, jar: ((await CookieManager.get(url)) ?? {}) as CookieJar });
  return out;
}

/**
 * Sitenin çerezlerini süresi geçmiş olarak yeniden yazar (Android'de alan bazlı silme yok).
 * Kalan çerez sayısını döndürür; 0 değilse kullanıcıya "tümünü temizle" seçeneği sunulur.
 */
export async function clearSiteCookies(urls: string[]): Promise<number> {
  const past = new Date(0).toISOString();
  for (const url of urls) {
    const jar = ((await CookieManager.get(url)) ?? {}) as CookieJar;
    const host = new URL(url).hostname;
    for (const [key, c] of Object.entries(jar)) {
      const name = c?.name || key;
      for (const domain of [undefined, host, `.${host.replace(/^www\./, '')}`]) {
        await CookieManager.set(url, { name, value: '', path: '/', expires: past, ...(domain ? { domain } : {}) }).catch(() => false);
      }
    }
  }
  await CookieManager.flush().catch(() => {});
  let left = 0;
  for (const url of urls) left += Object.keys(((await CookieManager.get(url)) ?? {}) as CookieJar).length;
  return left;
}

export async function clearAllCookies(): Promise<void> {
  await CookieManager.clearAll();
  await CookieManager.flush().catch(() => {});
}

/** Bellekteki çerezleri diske yazar. Android ~30 sn'de bir yazar; uygulama güncellemesi süreci öldürünce yazılmamış çerez kaybolur. */
export async function flushCookies(): Promise<void> {
  await CookieManager.flush().catch(() => {});
}

/** Tanımlı oturum çerezlerinden biri var mı. Yalnız ad bakılır, değer okunmaz ve dönmez. Ad listesi boşsa undefined. */
export async function hasSessionCookie(urls: string[], names: string[] | undefined): Promise<boolean | undefined> {
  if (!names?.length) return undefined;
  try {
    for (const url of urls) {
      const jar = ((await CookieManager.get(url)) ?? {}) as CookieJar;
      if (Object.entries(jar).some(([k, c]) => names.includes(c?.name || k) && !!c?.value)) return true;
    }
    return false;
  } catch {
    return undefined;
  }
}
