import Constants from 'expo-constants';
import { Platform } from 'react-native';
import { tphNotifyAvailable } from '../../../modules/tph-notify';

/** Bildirim yakalama yalnız dinleyicili derlemede (TPH_NOTIFY_LISTENER=1) etkindir. */
export function notifyCaptureEnabled(): boolean {
  return Constants.expoConfig?.extra?.notifyListener === true && Platform.OS === 'android' && !!tphNotifyAvailable;
}
