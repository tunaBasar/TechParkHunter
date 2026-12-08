import { Platform } from 'react-native';
import * as SecureStore from 'expo-secure-store';

/** Token ve sunucu adresi: telefonda SecureStore (Keystore/Keychain), web hedefinde localStorage. */
const web = Platform.OS === 'web';

export async function getItem(key: string): Promise<string | null> {
  if (web) return globalThis.localStorage?.getItem(key) ?? null;
  return SecureStore.getItemAsync(key);
}

export async function setItem(key: string, value: string | null): Promise<void> {
  if (web) {
    if (value == null) globalThis.localStorage?.removeItem(key);
    else globalThis.localStorage?.setItem(key, value);
    return;
  }
  if (value == null) await SecureStore.deleteItemAsync(key);
  else await SecureStore.setItemAsync(key, value);
}

export const KEYS = { token: 'tph_token', server: 'tph_server', user: 'tph_user' } as const;
export const MOBILE_DEFAULT_SERVER = 'https://82-70-229-159.sslip.io';
/** Web (masaüstü) sürümü arayüzü sunan sunucunun kendisiyle konuşur (aynı köken); telefonda sabit varsayılan. */
export const DEFAULT_SERVER = web && typeof window !== 'undefined' && window.location?.origin?.startsWith('http') ? window.location.origin : MOBILE_DEFAULT_SERVER;

export function normalizeServer(input: string): string {
  let s = input.trim().replace(/\/+$/, '');
  if (s && !/^https?:\/\//i.test(s)) s = `https://${s}`;
  return s;
}
