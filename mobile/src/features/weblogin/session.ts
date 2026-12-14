/**
 * Telefondaki oturum kontrolü (Platformlar, oturum tazeleme ve giriş ekranı aynı yolu kullanır):
 * member_url gizli sayfada açılır, sonuç sessionDecision ile verilir. member_url yoksa sayfa açılmaz, bilinmiyor.
 */
import { INJECT_PROBE, probeFromMessage, type PhoneCheckResult, type SessionSite } from './nav';

export type CheckSite = SessionSite & { cookie_urls: string[] };
type Load = (url: string, inject: string, timeoutMs?: number) => Promise<Record<string, unknown> | null>;

type HasCookie = (urls: string[], names: string[] | undefined) => Promise<boolean | undefined>;
// Yerel çerez modülü yalnız gerektiğinde yüklenir.
const nativeHasCookie: HasCookie = async (u, n) => (await import('./nativeCookies')).hasSessionCookie(u, n);

export async function checkSession(s: CheckSite, load: Load, alive: () => boolean = () => true, hasCookie: HasCookie = nativeHasCookie): Promise<PhoneCheckResult> {
  if (!s.member_url) return 'unknown';
  if (!alive()) throw new Error('aborted');
  const m = await load(s.member_url, INJECT_PROBE, 25_000);
  // Sayfa kontrol bitmeden kapandı: sonuç yok sayılır, son bilinen kalır.
  if (!m && !alive()) throw new Error('aborted');
  const urls = s.cookie_urls.length ? s.cookie_urls : [new URL(s.member_url).origin];
  const cookie = await hasCookie(urls, s.session_cookies);
  return probeFromMessage(s, m, cookie);
}
