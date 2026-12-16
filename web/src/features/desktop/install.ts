/** Eklenti yardımcıları. Uygulama yerel başlatıcıyla kendi penceresinde açılır, yükleme adımı yoktur. */
import { Platform } from 'react-native';
import { DEFAULT_SERVER } from '@/lib/storage';

const hasWindow = Platform.OS === 'web' && typeof window !== 'undefined';

/** Eklenti uygulama sayfasına `data-tph-extension` işareti koyarsa kurulu sayılır. */
export function extensionInstalled(): boolean {
  if (!hasWindow || typeof document === 'undefined') return false;
  return document.documentElement?.hasAttribute('data-tph-extension') ?? false;
}

/** Eklentinin indirme sayfası. */
export const EXTENSION_PAGE = '/indir/eklenti.html';

/** Eklenti ayarındaki "sunucu adresi" alanına girilecek değer: bu uygulamanın adresi. */
export function appOrigin(): string {
  return hasWindow && window.location?.origin?.startsWith('http') ? window.location.origin : DEFAULT_SERVER;
}
