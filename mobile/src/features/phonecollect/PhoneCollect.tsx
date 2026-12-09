/**
 * Telefon toplayıcısı: uygulama kökünde tek gizli WebView. Tetikleyiciler: Akış'ta "Şimdi topla"
 * (run(true)) ve uygulama öne geldiğinde en fazla 6 saatte bir.
 */
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { AppState } from 'react-native';
import { useQueryClient } from '@tanstack/react-query';
import { api } from '@/api';
import { useAuth } from '@/lib/auth';
import { getItem, setItem } from '@/lib/storage';
import { useToast } from '@/ui/Toast';
import { INJECT_HARVEST, dueForCollect } from './extract';
import { hiddenSupported, useHiddenPage } from './HiddenPage';
import { hiddenQueue } from '@/features/refresh/schedule';
import { ShareBridge } from '@/features/share/ShareBridge';
import { SessionRefresh } from '@/features/refresh/SessionRefresh';
import { runPhoneCollect, summaryText, type CollectSummary } from './run';
import { dayKey } from './linkedin';
import { mergeLast, stoppedToday, type LastMap, type LinkedinStop } from './lastCollect';

const LAST_KEY = 'tph_phone_collect_at';
const SITES_KEY = 'tph_phone_collect_sites';
const LI_STOP_KEY = 'tph_linkedin_stop';

async function readJson<T>(key: string): Promise<T | null> {
  try {
    const raw = await getItem(key);
    return raw ? (JSON.parse(raw) as T) : null;
  } catch {
    return null;
  }
}

type Ctx = {
  running: boolean;
  last: { at: number; summary: CollectSummary; text: string } | null;
  run: (manual: boolean) => Promise<void>;
  supported: boolean;
  /** Telefonun site başına son toplama kaydı. */
  sites: LastMap;
  /** LinkedIn bugün durduysa nedeni. */
  linkedinStop: LinkedinStop | null;
};
const PhoneCollectCtx = createContext<Ctx>({ running: false, last: null, run: async () => {}, supported: false, sites: {}, linkedinStop: null });
export const usePhoneCollect = () => useContext(PhoneCollectCtx);

export function PhoneCollectProvider({ children }: { children: ReactNode }) {
  const { token } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const { element, load } = useHiddenPage();
  const [running, setRunning] = useState(false);
  const [last, setLast] = useState<Ctx['last']>(null);
  const [sites, setSites] = useState<LastMap>({});
  const [liStop, setLiStop] = useState<LinkedinStop | null>(null);
  useEffect(() => {
    void readJson<LastMap>(SITES_KEY).then((v) => v && setSites(v));
    void readJson<LinkedinStop>(LI_STOP_KEY).then((v) => v && setLiStop(v));
  }, []);
  const busy = useRef(false);
  const alive = useRef(true);
  useEffect(() => () => void (alive.current = false), []);

  const run = useCallback(
    async (manual: boolean) => {
      if (!hiddenSupported || !token || busy.current) return;
      if (!manual) {
        const prev = Number((await getItem(LAST_KEY).catch(() => null)) || 0) || null;
        if (!dueForCollect(prev, Date.now())) return;
      }
      busy.current = true;
      setRunning(true);
      try {
        const summary = await runPhoneCollect({
          sites: api.live.sites,
          sources: api.phone.sources,
          load: (url) => hiddenQueue.run(() => load(url, INJECT_HARVEST, 30_000)),
          ingest: api.phone.ingest,
          sleep: (ms) => new Promise((r) => setTimeout(r, ms)),
          cancelled: () => !alive.current,
          linkedinStopped: async () => stoppedToday(await readJson<LinkedinStop>(LI_STOP_KEY), Date.now()),
          stopLinkedin: async (reason) => {
            const v: LinkedinStop = { day: dayKey(Date.now()), reason };
            setLiStop(v);
            await setItem(LI_STOP_KEY, JSON.stringify(v));
          },
        });
        const merged = mergeLast((await readJson<LastMap>(SITES_KEY)) ?? {}, summary, Date.now());
        setSites(merged);
        await setItem(SITES_KEY, JSON.stringify(merged)).catch(() => {});
        await setItem(LAST_KEY, String(Date.now())).catch(() => {});
        const text = summaryText(summary);
        setLast({ at: Date.now(), summary, text });
        // Bugün listesi ve özeti yenilensin.
        if (summary.found) void qc.invalidateQueries({ queryKey: ['jobs'] });
        void qc.invalidateQueries({ queryKey: ['activity'] });
        void qc.invalidateQueries({ queryKey: ['live-status'] });
        if (summary.verify) toast(text, 'err');
        else if (manual && (summary.pages || summary.failed)) toast(text);
      } catch (e) {
        // Eski sunucuda uçlar yoksa (404) sessiz geç; elle başlatıldıysa bildir.
        if (manual) toast(`Telefondan toplama başarısız: ${(e as Error).message}`, 'err');
      } finally {
        busy.current = false;
        setRunning(false);
      }
    },
    [token, load, qc, toast],
  );

  // Öne gelişte (ve açılışta) en fazla 6 saatte bir.
  const runRef = useRef(run);
  runRef.current = run;
  useEffect(() => {
    if (!token || !hiddenSupported) return;
    void runRef.current(false);
    const sub = AppState.addEventListener('change', (s) => {
      if (s === 'active') void runRef.current(false);
    });
    return () => sub.remove();
  }, [token]);

  const value = useMemo(() => ({ running, last, run, supported: hiddenSupported, sites, linkedinStop: liStop }), [running, last, run, sites, liStop]);
  return (
    <PhoneCollectCtx.Provider value={value}>
      <SessionRefresh>{children}</SessionRefresh>
      <ShareBridge />
      {element}
    </PhoneCollectCtx.Provider>
  );
}
