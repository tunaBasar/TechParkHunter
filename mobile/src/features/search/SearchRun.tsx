/**
 * Arama çalışması: Bugün ekranındaki "Ara" düğmesi. Uygulama kökünde tek sürücü; arka planda yoklama durur,
 * öne gelince devam eder. Açılışta süren (zamanlanmış) çalışma `waiting_phone` ise telefon aşaması tamamlanır.
 */
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { AppState } from 'react-native';
import { useQueryClient } from '@tanstack/react-query';
import { api } from '@/api';
import { ApiError } from '@/api/client';
import type { SearchRun } from '@/api/schemas';
import { useAuth } from '@/lib/auth';
import { errMsg } from '@/lib/format';
import { usePhoneCollect } from '@/features/phonecollect/PhoneCollect';
import { uploadCapturedNotifications } from '@/features/notify';
import { driveRun, scoreCollected } from './machine';

export const NOT_SUPPORTED = 'Sunucu aramayı desteklemiyor.';

type Ctx = {
  run: SearchRun | null;
  running: boolean;
  error: string;
  lost: boolean;
  start: () => void;
  /** POST /api/ai/stop; sunucuda yoksa (404) false olur ve Durdur düğmeleri gizlenir. */
  stopSupported: boolean;
  stopping: boolean;
  stopAi: () => Promise<boolean>;
  /** Durdur > Puanla: toplama kesilir, toplananlar değerlendirilir. */
  scoreCollected: () => Promise<void>;
};
const SearchRunCtx = createContext<Ctx>({ run: null, running: false, error: '', lost: false, start: () => {}, stopSupported: false, stopping: false, stopAi: async () => false, scoreCollected: async () => {} });
export const useSearchRun = () => useContext(SearchRunCtx);

const is = (e: unknown, status: number) => e instanceof ApiError && e.status === status;
const transient = (e: unknown) => e instanceof ApiError && (e.status === 0 || e.status >= 500);

export function SearchRunProvider({ children }: { children: ReactNode }) {
  const { token } = useAuth();
  const qc = useQueryClient();
  const phone = usePhoneCollect();
  const phoneRun = useRef(phone.run);
  phoneRun.current = phone.run;
  const [run, setRun] = useState<SearchRun | null>(null);
  const [error, setError] = useState('');
  const [lost, setLost] = useState(false);
  const seen = useRef(false);
  const [driving, setDriving] = useState(false);
  const busy = useRef(false);
  const stopped = useRef(false);

  const drive = useCallback(
    async (start: boolean) => {
      if (!token || busy.current) return;
      busy.current = true;
      stopped.current = false;
      setDriving(true);
      if (start) {
        setError('');
        // Telefonun yakaladığı iş bildirimleri `saved` aşamasından önce sunucuda olsun.
        await uploadCapturedNotifications().catch(() => {});
      }
      try {
        const done = await driveRun(
          {
            start: api.search.start,
            latest: () => api.search.latest().catch((e) => (is(e, 404) ? null : Promise.reject(e))),
            phoneDone: api.search.phoneDone,
            collectPhone: async (id) => (await phoneRun.current(false, id))?.found ?? 0,
            sleep: (ms) => new Promise((r) => setTimeout(r, ms)),
            stopped: () => stopped.current,
            onUpdate: (r) => {
              seen.current = true;
              setError('');
              setRun(r);
            },
            isConflict: (e) => is(e, 409),
            isTransient: transient,
            onConnection: setLost,
          },
          start,
        );
        if (done) {
          void qc.invalidateQueries({ queryKey: ['jobs'] });
          void qc.invalidateQueries({ queryKey: ['activity'] });
          void qc.invalidateQueries({ queryKey: ['live-status'] });
        }
      } catch (e) {
        if (start || seen.current) setError(is(e, 404) ? NOT_SUPPORTED : errMsg(e));
      } finally {
        busy.current = false;
        setLost(false);
        setDriving(false);
      }
    },
    [token, qc],
  );

  const [stopSupported, setStopSupported] = useState(true);
  const [stopping, setStopping] = useState(false);
  const stopAi = useCallback(async () => {
    if (stopping) return false;
    setStopping(true);
    try {
      await api.ai.stop();
      return true;
    } catch (e) {
      if (is(e, 404) || is(e, 405)) setStopSupported(false);
      else setError(errMsg(e));
      return false;
    } finally {
      setStopping(false);
      void qc.invalidateQueries({ queryKey: ['jobs'] });
      void qc.invalidateQueries({ queryKey: ['activity'] });
    }
  }, [qc, stopping]);

  const runRef = useRef(run);
  runRef.current = run;
  const cancelPhone = phone.cancel;
  const score = useCallback(async () => {
    const id = runRef.current?.id;
    if (!id) return;
    try {
      await scoreCollected(id, { collectStop: api.search.collectStop, aiStop: stopAi, cancelPhone, isGone: (e) => is(e, 404) || is(e, 405) || is(e, 409) });
    } catch (e) {
      setError(errMsg(e));
    }
  }, [stopAi, cancelPhone]);

  const driveRef = useRef(drive);
  driveRef.current = drive;
  useEffect(() => {
    if (!token) return;
    void driveRef.current(false);
    const sub = AppState.addEventListener('change', (s) => {
      if (s === 'active') {
        stopped.current = false;
        void driveRef.current(false);
      } else if (s === 'background') stopped.current = true;
    });
    return () => {
      stopped.current = true;
      sub.remove();
    };
  }, [token]);

  const value = useMemo<Ctx>(
    () => ({ run, running: driving, error, lost, start: () => void drive(true), stopSupported, stopping, stopAi, scoreCollected: score }),
    [run, driving, error, lost, drive, stopSupported, stopping, stopAi, score],
  );
  return <SearchRunCtx.Provider value={value}>{children}</SearchRunCtx.Provider>;
}
