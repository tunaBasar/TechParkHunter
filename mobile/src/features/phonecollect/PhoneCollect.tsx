/**
 * Telefon toplayıcısı: uygulama kökünde tek gizli WebView. Yalnız bir arama çalışması içinden
 * (`waiting_phone`) ya da elle başlar; açılışta ya da öne gelişte kendiliğinden toplama yapılmaz.
 */
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { api } from '@/api';
import { useAuth } from '@/lib/auth';
import { getItem, setItem } from '@/lib/storage';
import { useToast } from '@/ui/Toast';
import { INJECT_HARVEST } from './extract';
import { hiddenSupported, useHiddenPage } from './HiddenPage';
import { hiddenQueue } from '@/features/refresh/schedule';
import { ShareBridge } from '@/features/share/ShareBridge';
import { SessionRefresh } from '@/features/refresh/SessionRefresh';
import { SearchRunProvider } from '@/features/search/SearchRun';
import { progressReporter, runPhoneCollect, summaryText, type CollectSummary } from './run';
import { ApiError } from '@/api/client';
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
  /** Toplar; özet ya da (desteklenmiyor, meşgul, hata) null. `manual` hatayı ve özeti bildirir. */
  run: (manual: boolean, runId?: string) => Promise<CollectSummary | null>;
  supported: boolean;
  /** Telefonun site başına son toplama kaydı. */
  sites: LastMap;
  /** LinkedIn bugün durduysa nedeni. */
  linkedinStop: LinkedinStop | null;
  /** Süren toplamayı keser (o ana kadarki ilanlar gönderilir). */
  cancel: () => void;
};
const PhoneCollectCtx = createContext<Ctx>({ running: false, last: null, run: async () => null, supported: false, sites: {}, linkedinStop: null, cancel: () => {} });
export const usePhoneCollect = () => useContext(PhoneCollectCtx);

export function PhoneCollectProvider({ children }: { children: ReactNode }) {
  const { token } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  // Site başına ayrı gizli sayfa: LinkedIn ve Indeed aynı anda.
  const liPage = useHiddenPage();
  const inPage = useHiddenPage();
  const liLoad = liPage.load;
  const inLoad = inPage.load;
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
  const cancelled = useRef(false);
  const cancel = useCallback(() => void (cancelled.current = true), []);
  useEffect(() => () => void (alive.current = false), []);

  const run = useCallback(
    async (manual: boolean, runId?: string): Promise<CollectSummary | null> => {
      if (!hiddenSupported || !token || busy.current) return null;
      busy.current = true;
      cancelled.current = false;
      setRunning(true);
      try {
        const progress = runId
          ? progressReporter(
              (site, done, total) => api.search.phoneProgress(runId, site, done, total),
              Date.now,
              5000,
              (e) => e instanceof ApiError && (e.status === 404 || e.status === 405),
            )
          : undefined;
        // Gizli sayfa kilidi toplamanın tamamı boyunca tutulur (tazeleme araya girmez); içeride siteler paralel.
        const summary = await hiddenQueue.run(() => runPhoneCollect({
          sites: api.live.sites,
          sources: api.phone.sources,
          load: (url, site) => (site.toLowerCase() === 'linkedin' ? liLoad : inLoad)(url, INJECT_HARVEST, 30_000),
          progress,
          ingest: api.phone.ingest,
          sleep: (ms) => new Promise((r) => setTimeout(r, ms)),
          cancelled: () => !alive.current || cancelled.current,
          linkedinStopped: async () => stoppedToday(await readJson<LinkedinStop>(LI_STOP_KEY), Date.now()),
          stopLinkedin: async (reason) => {
            const v: LinkedinStop = { day: dayKey(Date.now()), reason, at: Date.now() };
            setLiStop(v);
            await setItem(LI_STOP_KEY, JSON.stringify(v));
          },
        }));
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
        return summary;
      } catch (e) {
        // Eski sunucuda uçlar yoksa (404) sessiz geç; elle başlatıldıysa bildir.
        if (manual) toast(`Telefondan toplama başarısız: ${(e as Error).message}`, 'err');
        return null;
      } finally {
        busy.current = false;
        setRunning(false);
      }
    },
    [token, liLoad, inLoad, qc, toast],
  );

  const value = useMemo(() => ({ running, last, run, supported: hiddenSupported, sites, linkedinStop: liStop, cancel }), [running, last, run, sites, liStop, cancel]);
  return (
    <PhoneCollectCtx.Provider value={value}>
      <SessionRefresh>
        <SearchRunProvider>{children}</SearchRunProvider>
      </SessionRefresh>
      <ShareBridge />
      {liPage.element}
      {inPage.element}
    </PhoneCollectCtx.Provider>
  );
}
