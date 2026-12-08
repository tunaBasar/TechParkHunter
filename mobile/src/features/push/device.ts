/**
 * Yerel cihaz bildirim kaydı. Token = yerel FCM token (getDevicePushTokenAsync),
 * Expo push servisi kullanılmaz. google-services.json yoksa token alınamaz:
 * hata sessizce yutulur, durum 'no_firebase' olur (bildirimler yoklamayla gelir).
 */
import { Platform } from 'react-native';
import * as Application from 'expo-application';
import * as Notifications from 'expo-notifications';
import { getItem, setItem } from '@/lib/storage';
import { pushApi } from './api';

export const CHANNEL_ID = 'default';
const TOKEN_KEY = 'tph_push_token';

export type DeviceState = 'unsupported' | 'denied' | 'no_firebase' | 'registered' | 'error' | 'pending';

export const appVersion = () => Application.nativeApplicationVersion ?? '0.0.0';

/** Android 13+: kanal izin isteğinden ÖNCE oluşturulmalı (yoksa izin penceresi çıkmaz). */
export async function ensureChannel() {
  if (Platform.OS !== 'android') return;
  await Notifications.setNotificationChannelAsync(CHANNEL_ID, {
    name: 'Bildirimler',
    importance: Notifications.AndroidImportance.HIGH,
    vibrationPattern: [0, 200, 120, 200],
    lightColor: '#0f766e',
  });
}

export async function ensurePermission(ask = true): Promise<boolean> {
  const cur = await Notifications.getPermissionsAsync();
  if (cur.granted) return true;
  if (!ask || !cur.canAskAgain) return false;
  const r = await Notifications.requestPermissionsAsync();
  return r.granted;
}

async function sendToken(token: string) {
  const platform = Platform.OS === 'ios' ? 'ios' : 'android';
  await pushApi.register(token, platform, appVersion());
  await setItem(TOKEN_KEY, token);
}

/** İzin + kanal + token + sunucu kaydı. Hiçbir durumda fırlatmaz. */
export async function registerDevice(): Promise<DeviceState> {
  if (Platform.OS === 'web') return 'unsupported';
  try {
    await ensureChannel();
    if (!(await ensurePermission(true))) return 'denied';
  } catch {
    return 'error';
  }
  let token: string;
  try {
    const t = await Notifications.getDevicePushTokenAsync();
    token = typeof t.data === 'string' ? t.data : JSON.stringify(t.data);
    if (!token) return 'no_firebase';
  } catch {
    // FirebaseApp başlatılmamış (google-services.json yok) ya da Play Hizmetleri yok.
    return 'no_firebase';
  }
  try {
    await sendToken(token);
    return 'registered';
  } catch {
    return 'error';
  }
}

/** Token yenilenince sunucuya yeniden bildirir. */
export function listenTokenRefresh() {
  const sub = Notifications.addPushTokenListener((t) => {
    if (typeof t.data === 'string' && t.data) sendToken(t.data).catch(() => {});
  });
  return () => sub.remove();
}

/** Çıkışta (oturum token'ı silinmeden ÖNCE) çağrılır: cihaz kaydını sunucudan siler. */
export async function unregisterPushDevice(): Promise<void> {
  try {
    const token = await getItem(TOKEN_KEY);
    if (!token) return;
    await pushApi.unregister(token).catch(() => {});
    await setItem(TOKEN_KEY, null);
  } catch {
    // sessiz
  }
}

/** Uygulama içi yoklamadan gelen öğe için yerel bildirim (FCM yokken tek kaynak). */
export async function showLocal(title: string, body: string, url: string): Promise<boolean> {
  if (Platform.OS === 'web') return false;
  try {
    if (!(await ensurePermission(false))) return false;
    await Notifications.scheduleNotificationAsync({
      content: { title: title || 'TechPark Hunter', body, data: { url } },
      trigger: Platform.OS === 'android' ? { channelId: CHANNEL_ID } : null,
    });
    return true;
  } catch {
    return false;
  }
}
