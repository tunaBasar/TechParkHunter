/** Web/masaüstü: uygulama içi WebView yok; yalnızca uzak tarayıcıda giriş kullanılır. */
import type { CookieJar } from './cookies';

export const cookiesSupported = false;
export async function readCookies(_urls: string[]): Promise<{ url: string; jar: CookieJar }[]> {
  throw new Error('Uygulama içi giriş yalnızca telefonda kullanılabilir.');
}
export async function clearSiteCookies(_urls: string[]): Promise<number> {
  return 0;
}
export async function clearAllCookies(): Promise<void> {}

export async function flushCookies(): Promise<void> {}
export async function hasSessionCookie(_urls: string[], _names: string[] | undefined): Promise<boolean | undefined> {
  return undefined;
}
