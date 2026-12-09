/**
 * Uygulama içi (WebView) giriş: çerez okuma sonucunu sunucu yüküne çevirme. Saf fonksiyonlar.
 * Çerez DEĞERLERİ hiçbir yerde loglanmaz/saklanmaz; bu modül yalnızca yükü kurar.
 */
/** Sunucu bu sitelerin oturumunu hiç kullanmaz: çerez gönderilmez (LinkedIn ve Indeed yalnız telefonda). */
export const PHONE_ONLY_SITES = ['linkedin', 'indeed'];

/** Genel kural: server_reachable false olan siteye ve yalnız telefon sitelerine çerez gönderilmez. */
export function canSendCookies(site: { site: string; server_reachable: boolean }): boolean {
  return site.server_reachable && !PHONE_ONLY_SITES.includes(site.site.toLowerCase());
}

export type CookieJar = Record<string, { name?: string; value?: string } | undefined>;
export type CookieItem = { name: string; value: string; url: string };
export type CookiePayload = { site: string; cookies: CookieItem[]; user_agent?: string };

const NAME_RE = /^[!#$%&'*+\-.^_`|~0-9A-Za-z]+$/;

/**
 * Her cookie_url için okunan çerezleri tek listede birleştirir. Aynı ad+URL ikinci kez
 * eklenmez; geçersiz ad ya da boş değer atlanır.
 */
export function buildCookiePayload(site: string, jars: { url: string; jar: CookieJar }[], userAgent?: string | null): CookiePayload {
  const seen = new Set<string>();
  const cookies: CookieItem[] = [];
  for (const { url, jar } of jars) {
    for (const [key, c] of Object.entries(jar ?? {})) {
      const name = c?.name || key;
      const value = c?.value ?? '';
      if (!name || !NAME_RE.test(name) || value === '') continue;
      const k = `${url}\u0000${name}`;
      if (seen.has(k)) continue;
      seen.add(k);
      cookies.push({ name, value, url });
    }
  }
  const p: CookiePayload = { site, cookies };
  if (userAgent) p.user_agent = userAgent;
  return p;
}

/** Sonuç metni (logged_in: true/false/null). */
export function resultText(loggedIn: boolean | null, added: number): { kind: 'ok' | 'warn' | 'info'; text: string } {
  if (loggedIn === true) return { kind: 'ok', text: `Giriş doğrulandı. Sunucu tarayıcısına ${added} çerez aktarıldı.` };
  if (loggedIn === false)
    return { kind: 'warn', text: 'Giriş doğrulanamadı: çerezler aktarıldı ama sunucu oturumu açık görmedi. Sitede girişin tamamlandığından emin olup tekrar dene.' };
  return { kind: 'info', text: `${added} çerez aktarıldı. Sunucu kontrolü tamamlanamadı; Platformlar'da "Yeniden dene"ye bas.` };
}
