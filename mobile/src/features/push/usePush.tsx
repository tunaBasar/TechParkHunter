import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react';
import { AppState, Linking, Platform } from 'react-native';
import { router } from 'expo-router';
import * as Notifications from 'expo-notifications';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useAuth } from '@/lib/auth';
import { DEFAULT_SERVER, getItem, KEYS, setItem } from '@/lib/storage';
import { pushApi, type NotificationItem } from './api';
import { listenTokenRefresh, registerDevice, showLocal, type DeviceState } from './device';
import { isNewer, resolveApkUrl, routeFor } from './links';
import { plan } from './cursor';
import { appVersion } from './device';
import { notifyCaptureEnabled } from '../notify/enabled';

export const NOTIF_KEY = ['notifications'] as const;
const SEEN_KEY = 'tph_notif_seen_max';
const POLL_MS = 60_000;

const DeviceCtx = createContext<DeviceState>('pending');
/** Bu cihazın bildirim kaydı durumu. */
export const useDeviceState = () => useContext(DeviceCtx);

/** Bildirim kutusu (öndeyken 60 sn'de bir yoklanır; arka planda TanStack odak yöneticisi durdurur). */
export function useNotifications(enabled = true) {
  return useQuery({
    queryKey: NOTIF_KEY,
    queryFn: () => pushApi.notifications({ limit: 100 }),
    refetchInterval: POLL_MS,
    refetchIntervalInBackground: false,
    staleTime: 20_000,
    enabled,
  });
}

/** Okunmamış bildirim sayısı (rozet için). */
export function useUnreadCount(): number {
  const { token } = useAuth();
  const q = useNotifications(!!token);
  return (q.data ?? []).filter((n) => !n.read_at).length;
}

export function usePushStatus() {
  return useQuery({ queryKey: ['push-status'], queryFn: pushApi.status, staleTime: 60_000 });
}

export function useAppUpdate() {
  const { token } = useAuth();
  const notifyOn = notifyCaptureEnabled();
  return useQuery({
    queryKey: ['app-version', notifyOn ? 'notify' : 'standard'],
    queryFn: () => pushApi.version(notifyOn ? 'notify' : undefined),
    enabled: !!token && Platform.OS !== 'web',
    staleTime: 6 * 3600_000,
    select: (v) => ({ ...v, newer: isNewer(v.version, appVersion()), current: appVersion() }),
  });
}

export function openRoute(data: unknown) {
  const r = routeFor(data);
  if (r) router.push(r as never);
}

/** APK adresini (göreli olabilir) oturumdaki sunucuya göre çözüp açar; olmazsa `onError` ile bildirir. */
export async function openApk(url: string, onError?: (msg: string) => void) {
  try {
    const server = (await getItem(KEYS.server)) || DEFAULT_SERVER;
    await Linking.openURL(resolveApkUrl(url, server));
  } catch {
    onError?.('İndirme bağlantısı açılamadı. Daha sonra tekrar deneyin.');
  }
}

/** Liste ekranı öndeyken açık mı (NotificationsScreen ayarlar). */
let viewing = false;
let viewingListener: (() => void) | null = null;
export function setViewingNotifications(v: boolean) {
  viewing = v;
  if (v) viewingListener?.();
}

/** Kök düzende bir kez bağlanır: cihaz kaydı, dokunma yönlendirmesi, yoklama ve yerel bildirim. */
export function PushBootstrap({ children }: { children?: ReactNode }) {
  const { token } = useAuth();
  const qc = useQueryClient();
  const [state, setState] = useState<DeviceState>('pending');
  // undefined: henüz okunmadı; null: hiç kaydedilmemiş (ilk kurulum)
  const seen = useRef<number | null | undefined>(undefined);
  const busy = useRef(false);
  const [seenReady, setSeenReady] = useState(false);
  const notifs = useNotifications(!!token);

  useEffect(() => {
    if (Platform.OS === 'web') return;
    Notifications.setNotificationHandler({
      handleNotification: async () => ({ shouldShowBanner: true, shouldShowList: true, shouldPlaySound: false, shouldSetBadge: false }),
    });
    // Uygulamayı bildirime dokunarak açtıysa.
    const last = Notifications.getLastNotificationResponse();
    if (last) {
      openRoute(last.notification.request.content.data);
      Notifications.clearLastNotificationResponse();
    }
    const sub = Notifications.addNotificationResponseReceivedListener((r) => {
      openRoute(r.notification.request.content.data);
      qc.invalidateQueries({ queryKey: NOTIF_KEY });
    });
    const recv = Notifications.addNotificationReceivedListener(() => qc.invalidateQueries({ queryKey: NOTIF_KEY }));
    return () => {
      sub.remove();
      recv.remove();
    };
  }, [qc]);

  useEffect(() => {
    if (!token) return;
    let alive = true;
    registerDevice().then((s) => alive && setState(s));
    const off = listenTokenRefresh();
    getItem(SEEN_KEY).then((v) => {
      if (seen.current === undefined) seen.current = v ? parseInt(v, 10) || 0 : null;
      setSeenReady(true);
    });
    return () => {
      alive = false;
      off();
    };
  }, [token]);

  // Yeni öğe gelince yerel bildirim. İmleç yalnızca gösterim başarılıysa (ya da liste açıkken) ilerler;
  // birden çok kaçan öğe tek özet bildirimle gösterilir, aynı id iki kez gösterilmez.
  const evaluate = useCallback(async () => {
    const list = qc.getQueryData<NotificationItem[]>(NOTIF_KEY);
    if (!list || seen.current === undefined || busy.current) return;
    if (AppState.currentState !== 'active' && Platform.OS !== 'web') return;
    busy.current = true;
    try {
      const p = plan(list, seen.current, { fcm: state === 'registered', viewing });
      let ok = p.kind === 'none';
      if (p.kind === 'single') ok = await showLocal(p.item.title, p.item.body, p.item.url);
      else if (p.kind === 'summary') ok = await showLocal(p.title, p.body, p.url);
      if (ok && p.advanceTo !== null && p.advanceTo !== seen.current) {
        seen.current = p.advanceTo;
        await setItem(SEEN_KEY, String(p.advanceTo)).catch(() => {});
      }
    } finally {
      busy.current = false;
    }
  }, [qc, state]);

  useEffect(() => {
    if (seenReady) evaluate();
  }, [notifs.data, seenReady, evaluate]);
  useEffect(() => {
    viewingListener = () => void evaluate();
    return () => {
      viewingListener = null;
    };
  }, [evaluate]);

  return <DeviceCtx.Provider value={state}>{children}</DeviceCtx.Provider>;
}
