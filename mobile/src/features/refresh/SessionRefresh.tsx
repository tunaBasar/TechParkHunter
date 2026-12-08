/**
 * Uygulama öne gelince telefondaki site oturumlarını (site başına en çok 24 saatte bir) sessizce yoklar.
 * Gizli WebView tek ve sıralıdır; toplayıcıyla aynı kilidi paylaşır.
 */
import { useEffect, useRef, type ReactNode } from 'react';
import { AppState } from 'react-native';
import { api } from '@/api';
import { useAuth } from '@/lib/auth';
import { getItem, setItem } from '@/lib/storage';
import { showLocal } from '@/features/push/device';
import { hiddenSupported, useHiddenPage } from '@/features/phonecollect/HiddenPage';
import { INJECT_PROBE, probeResult } from '@/features/weblogin/nav';
import { buildCookiePayload } from '@/features/weblogin/cookies';
import { runRefresh, type Memo, type SiteInfo } from './run';
import { hiddenQueue, type Phone } from './schedule';

const MEMO_KEY = 'tph_phone_sessions';

async function loadMemo(): Promise<Memo> {
  try {
    const raw = await getItem(MEMO_KEY);
    const v = raw ? (JSON.parse(raw) as unknown) : {};
    return v && typeof v === 'object' ? (v as Memo) : {};
  } catch {
    return {};
  }
}

export function SessionRefresh({ children }: { children?: ReactNode }) {
  const { token } = useAuth();
  const { element, load } = useHiddenPage();
  const busy = useRef(false);
  const loadRef = useRef(load);
  loadRef.current = load;

  useEffect(() => {
    if (!token || !hiddenSupported) return;
    let alive = true;
    const go = async () => {
      if (busy.current) return;
      busy.current = true;
      try {
        await runRefresh({
          sites: async () => (await api.live.sites()).map((s): SiteInfo => ({ site: s.site, label: s.label, server_reachable: s.server_reachable, cookie_urls: s.cookie_urls, login_url: s.login_url })),
          status: async () => (await api.live.status()).map((s) => ({ site: s.site, needs_reconnect: s.needs_reconnect })),
          probe: (s) =>
            hiddenQueue.run(async (): Promise<Phone> => {
              const url = s.login_url;
              const m = await loadRef.current(url, INJECT_PROBE, 20_000);
              if (!m || typeof m.url !== 'string') return 'unknown';
              return probeResult(url, { url: m.url, title: typeof m.title === 'string' ? m.title : '', password: m.password === true, logout: m.logout === true });
            }),
          resend: async (s) => {
            const { readCookies } = await import('@/features/weblogin/nativeCookies');
            const jars = await readCookies(s.cookie_urls);
            await api.live.cookies(buildCookiePayload(s.site, jars));
          },
          notify: showLocal,
          load: loadMemo,
          save: (m) => setItem(MEMO_KEY, JSON.stringify(m)),
          now: Date.now,
          cancelled: () => !alive,
        });
      } catch {
        // eski sunucu (404) ya da ağ hatası: sessiz geç
      } finally {
        busy.current = false;
      }
    };
    void go();
    const sub = AppState.addEventListener('change', (s) => {
      if (s === 'active') void go();
    });
    return () => {
      alive = false;
      sub.remove();
    };
  }, [token]);

  return (
    <>
      {children}
      {element}
    </>
  );
}
