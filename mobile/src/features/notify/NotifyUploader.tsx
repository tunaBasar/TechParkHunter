import { useEffect } from 'react';
import { AppState } from 'react-native';
import { useAuth } from '@/lib/auth';
import { loadAllowed } from './apps';
import { setAllowedPackages } from '../../../modules/tph-notify';
import { notifyCaptureEnabled } from './enabled';
import { uploadCapturedNotifications } from './upload';

/** Oturum açıkken uygulama öne gelince kuyruğu yükler; izin listesini yerel modüle eşitler. */
export function NotifyUploader() {
  const { token } = useAuth();
  useEffect(() => {
    if (!notifyCaptureEnabled()) return;
    void loadAllowed().then(setAllowedPackages);
  }, []);
  useEffect(() => {
    if (!token || !notifyCaptureEnabled()) return;
    void uploadCapturedNotifications();
    const sub = AppState.addEventListener('change', (s) => {
      if (s === 'active') void uploadCapturedNotifications();
    });
    return () => sub.remove();
  }, [token]);
  return null;
}
