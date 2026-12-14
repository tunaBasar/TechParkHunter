/**
 * Telefonda oturum tazeleme akışı. Bağımlılıklar dışarıdan verilir (birim testli).
 * Çerez değerleri bu modülde saklanmaz ya da loglanmaz.
 */
import { dueForRefresh, sessionDropped, shouldResend, type Phone } from './schedule';

export type SiteInfo = { site: string; label: string; login_url: string; server_reachable: boolean; cookie_urls: string[]; member_url?: string | null; session_cookies?: string[] };
export type ServerStatus = { site: string; needs_reconnect: boolean };
export type SiteMemo = { at: number; state: Phone; resent?: number };
export type Memo = Record<string, SiteMemo>;

export const RESEND_EVERY_MS = 6 * 3600_000;

export type Deps = {
  sites: () => Promise<SiteInfo[]>;
  status: () => Promise<ServerStatus[]>;
  /** Gizli WebView ile telefondaki oturumu yoklar. Çağıran tek WebView'u garanti eder. */
  probe: (s: SiteInfo) => Promise<Phone>;
  /** Telefondaki çerezleri sunucuya gönderir. */
  resend: (s: SiteInfo) => Promise<void>;
  notify: (title: string, body: string, url: string) => Promise<unknown>;
  load: () => Promise<Memo>;
  save: (m: Memo) => Promise<void>;
  now: () => number;
  cancelled?: () => boolean;
};

export type RefreshSummary = { probed: string[]; dropped: string[]; resent: string[] };

export async function runRefresh(d: Deps): Promise<RefreshSummary> {
  const out: RefreshSummary = { probed: [], dropped: [], resent: [] };
  const sites = await d.sites();
  const status = await d.status().catch(() => [] as ServerStatus[]);
  const need = new Map(status.map((s) => [s.site, s.needs_reconnect]));
  const memo = await d.load();
  for (const s of sites) {
    if (d.cancelled?.()) break;
    const prev = memo[s.site];
    const t = d.now();
    let state: Phone | null = null;
    if (dueForRefresh(prev?.at, t)) {
      state = await d.probe(s).catch((): Phone => 'unknown');
      out.probed.push(s.site);
      // Engel ya da belirsiz sonuç önceki bilgiyi bozmaz.
      const keep = state === 'unknown' || state === 'blocked';
      if (sessionDropped(prev?.state, state)) {
        out.dropped.push(s.site);
        await d.notify('TechPark Hunter', `${s.label || s.site} oturumu kapandı`, '/platformlar').catch(() => {});
      }
      memo[s.site] = { at: t, state: keep ? (prev?.state ?? state) : state, resent: prev?.resent };
      if (keep) state = null;
    }
    const phone: Phone = state ?? prev?.state ?? 'unknown';
    const lastResend = memo[s.site]?.resent ?? 0;
    if (shouldResend(s, phone, need.get(s.site) === true) && t - lastResend >= RESEND_EVERY_MS) {
      try {
        await d.resend(s);
        out.resent.push(s.site);
      } catch {
        // sessiz; sonraki öne gelişte yeniden denenir
      }
      memo[s.site] = { ...(memo[s.site] ?? { at: t, state: phone }), resent: t };
    }
  }
  await d.save(memo);
  return out;
}
