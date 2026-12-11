import { Platform } from 'react-native';
import { tphNotifyAvailable } from '../../../modules/tph-notify';

/** Dinleyici her derlemede var; yalnız Android ve yerel modül yoksa kapalı. */
export function notifyCaptureEnabled(): boolean {
  return Platform.OS === 'android' && !!tphNotifyAvailable;
}
