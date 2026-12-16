/**
 * Masaüstü uygulaması olarak yükleme (PWA). Chrome/Edge `beforeinstallprompt` olayını verirse düğme
 * gerçek yükleme penceresini açar; vermezse kullanıcı adres çubuğundaki yükle simgesini kullanır.
 */
import { useEffect, useState } from 'react';
import { Platform } from 'react-native';

type PromptEvent = Event & { prompt: () => Promise<void>; userChoice: Promise<{ outcome: 'accepted' | 'dismissed' }> };

let deferred: PromptEvent | null = null;
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((l) => l());

const hasWindow = Platform.OS === 'web' && typeof window !== 'undefined' && typeof window.addEventListener === 'function';

if (hasWindow) {
  window.addEventListener('beforeinstallprompt', (e) => {
    e.preventDefault();
    deferred = e as PromptEvent;
    emit();
  });
  window.addEventListener('appinstalled', () => {
    deferred = null;
    emit();
  });
}

/** Uygulama kendi penceresinde (yüklü PWA) mı açık. */
export function isStandalone(): boolean {
  if (!hasWindow) return false;
  try {
    return window.matchMedia?.('(display-mode: standalone)').matches || window.matchMedia?.('(display-mode: window-controls-overlay)').matches || false;
  } catch {
    return false;
  }
}

export type InstallState = 'installed' | 'prompt' | 'manual';

export function installState(standalone: boolean, canPrompt: boolean): InstallState {
  if (standalone) return 'installed';
  return canPrompt ? 'prompt' : 'manual';
}

export function useInstall() {
  const [, tick] = useState(0);
  useEffect(() => {
    const l = () => tick((n) => n + 1);
    listeners.add(l);
    return () => void listeners.delete(l);
  }, []);
  const state = installState(isStandalone(), !!deferred);
  const install = async (): Promise<boolean> => {
    const ev = deferred;
    if (!ev) return false;
    await ev.prompt();
    const r = await ev.userChoice.catch(() => ({ outcome: 'dismissed' as const }));
    deferred = null;
    emit();
    return r.outcome === 'accepted';
  };
  return { state, install };
}

/** Eklenti uygulama sayfasına `data-tph-extension` işareti koyarsa kurulu sayılır. */
export function extensionInstalled(): boolean {
  if (!hasWindow || typeof document === 'undefined') return false;
  return document.documentElement?.hasAttribute('data-tph-extension') ?? false;
}

/** Sunucunun eklenti indirme sayfası. */
export const EXTENSION_PAGE = '/indir/eklenti.html';
