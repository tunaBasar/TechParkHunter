/**
 * TphNotify yerel modülü (yalnız Android). Web, iOS ve jest'te modül yoktur: bütün çağrılar no-op.
 * Kuyruk biçimi: drain(limit) en eski kayıtları SİLMEDEN verir, yükleme başarılıysa ack(ids) siler.
 */
import { Platform } from 'react-native';
import { requireOptionalNativeModule } from 'expo-modules-core';

export type CapturedItem = { id: string; package: string; title: string; text: string; posted_at: number };

type Native = {
  isAccessGranted(): boolean;
  openAccessSettings(): boolean;
  openAppDetails(): boolean;
  setAllowedPackages(pkgs: string[]): void;
  getAllowedPackages(): string[];
  drain(limit: number): CapturedItem[];
  recent(limit: number): CapturedItem[];
  ack(ids: string[]): number;
  count(): number;
};

let N: Native | null = null;
if (Platform.OS === 'android') {
  try {
    N = requireOptionalNativeModule<Native>('TphNotify');
  } catch {
    N = null;
  }
}

export const tphNotifyAvailable = N !== null;

function safe<T>(fn: () => T, dflt: T): T {
  if (!N) return dflt;
  try {
    return fn();
  } catch {
    return dflt;
  }
}

export const isAccessGranted = () => safe(() => N!.isAccessGranted(), false);
export const openAccessSettings = () => safe(() => N!.openAccessSettings(), false);
export const openAppDetails = () => safe(() => N!.openAppDetails(), false);
export const setAllowedPackages = (pkgs: string[]) => safe(() => N!.setAllowedPackages(pkgs), undefined);
export const getAllowedPackages = () => safe(() => N!.getAllowedPackages(), [] as string[]);
export const drain = (limit = 50) => safe(() => N!.drain(limit), [] as CapturedItem[]);
export const recent = (limit = 5) => safe(() => N!.recent(limit), [] as CapturedItem[]);
export const ack = (ids: string[]) => safe(() => N!.ack(ids), 0);
export const count = () => safe(() => N!.count(), 0);
