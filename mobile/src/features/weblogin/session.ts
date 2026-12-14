/**
 * Telefondaki oturum kontrolü (Platformlar, oturum tazeleme ve giriş ekranı aynı yolu kullanır):
 * member_url gizli sayfada açılır, sonuç sessionVerdict ile verilir. member_url yoksa sayfa açılmaz, bilinmiyor.
 */
import { INJECT_PROBE, injectMarkers, probeVerdict, type CheckReason, type PhoneCheckResult, type SessionSite } from './nav';

export type CheckSite = SessionSite & { cookie_urls: string[]; site?: string };
type Load = (url: string, inject: string, timeoutMs?: number) => Promise<Record<string, unknown> | null>;

type HasCookie = (urls: string[], names: string[] | undefined) => Promise<boolean | undefined>;
// Yerel çerez modülü yalnız gerektiğinde yüklenir.
const nativeHasCookie: HasCookie = async (u, n) => (await import('./nativeCookies')).hasSessionCookie(u, n);

/** Sunucuya yazılan kontrol özeti: çerez değeri, sorgu dizesi, sayfa içeriği yok. */
export type CheckLog = {
  site?: string;
  result: PhoneCheckResult;
  reason: CheckReason;
  final_host: string;
  final_path: string;
  flags: { password: boolean | null; email: boolean | null; form: boolean | null; challenge: boolean | null; settled: boolean | null; cookie: boolean | null };
  /** Bulunan işaret adları ("in:profile_area", "out:login_link"); sayfa metni değil. */
  markers?: string[];
};
export type CheckDetail = { result: PhoneCheckResult; reason: CheckReason; log: CheckLog };

function hostPath(url: unknown): { host: string; path: string } {
  if (typeof url !== 'string') return { host: '', path: '' };
  const m = /^https?:\/\/([^/?#:@]+)(?::\d+)?([^?#]*)/i.exec(url);
  return m ? { host: m[1].toLowerCase(), path: m[2] || '/' } : { host: '', path: '' };
}

const markerNames = (v: unknown, p: 'in' | 'out'): string[] =>
  Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string' && /^[a-z0-9_]{1,40}$/.test(x)).map((x) => `${p}:${x}`) : [];

const flag = (v: unknown): boolean | null => (typeof v === 'boolean' ? v : null);

export async function checkSessionDetail(s: CheckSite, load: Load, alive: () => boolean = () => true, hasCookie: HasCookie = nativeHasCookie): Promise<CheckDetail> {
  const empty = { password: null, email: null, form: null, challenge: null, settled: null, cookie: null };
  const mc = s.member_url ? null : s.marker_check?.url ? s.marker_check : null;
  const target = s.member_url || mc?.url;
  if (!target) return { result: 'unknown', reason: 'no_member', log: { site: s.site, result: 'unknown', reason: 'no_member', final_host: '', final_path: '', flags: empty } };
  if (!alive()) throw new Error('aborted');
  const m = await load(target, mc ? injectMarkers(mc) : INJECT_PROBE, 25_000);
  // Sayfa kontrol bitmeden kapandı: sonuç yok sayılır, son bilinen kalır.
  if (!m && !alive()) throw new Error('aborted');
  const urls = s.cookie_urls.length ? s.cookie_urls : [new URL(target).origin];
  const cookie = await hasCookie(urls, s.session_cookies);
  const v = probeVerdict(s, m, cookie);
  const hp = hostPath(m?.url);
  return {
    ...v,
    log: {
      site: s.site,
      ...v,
      final_host: hp.host,
      final_path: hp.path,
      flags: { password: flag(m?.password), email: flag(m?.email), form: flag(m?.form), challenge: flag(m?.challenge), settled: flag(m?.settled), cookie: flag(cookie) },
      ...(mc ? { markers: [...markerNames(m?.markers_in, 'in'), ...markerNames(m?.markers_out, 'out')] } : {}),
    },
  };
}

export async function checkSession(s: CheckSite, load: Load, alive: () => boolean = () => true, hasCookie: HasCookie = nativeHasCookie): Promise<PhoneCheckResult> {
  return (await checkSessionDetail(s, load, alive, hasCookie)).result;
}

/** Aynı anda tek kontrol: uçuşta olan varsa yeni çağrı ona katılır (aynı promise). */
export function singleFlight<T>() {
  let cur: Promise<T> | null = null;
  return {
    busy: () => cur !== null,
    run(fn: () => Promise<T>): Promise<T> {
      if (cur) return cur;
      const p = fn().finally(() => {
        if (cur === p) cur = null;
      });
      cur = p;
      return p;
    },
  };
}
