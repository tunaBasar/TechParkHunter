import { Pressable, Text, View } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { router } from 'expo-router';
import { Button, Card, ListRow, Notice, Txt } from '@/ui';
import { useToast } from '@/ui/Toast';
import { font, useTheme } from '@/theme';
import { notifyCaptureEnabled } from '../notify/enabled';
import { openApk, useAppUpdate, useDeviceState, usePushStatus, useUnreadCount } from './usePush';

const DEVICE_TEXT = {
  pending: 'Kontrol ediliyor',
  registered: 'Açık (bu cihaz kayıtlı)',
  no_firebase: 'Firebase kurulmadı: bildirimler uygulama açıkken gelir',
  denied: 'İzin verilmedi: Android ayarlarından aç',
  unsupported: 'Bu platformda yok',
  error: 'Kayıt başarısız, sonra tekrar denenecek',
} as const;

/** Ayarlar için tek satır: "Bildirim: " */
export function PushStatusRow() {
  const dev = useDeviceState();
  const st = usePushStatus();
  const unread = useUnreadCount();
  let sub: string = DEVICE_TEXT[dev];
  if (dev === 'registered' && st.data && !st.data.fcm_configured) sub = 'Cihaz kayıtlı, sunucuda Firebase hizmet hesabı yok (PUT /api/push/fcm)';
  return (
    <ListRow
      icon="notifications-outline"
      title={`Bildirim${unread ? `, ${unread} okunmamış` : ''}`}
      subtitle={sub}
      onPress={() => router.push('/bildirimler' as never)}
      chevron
    />
  );
}

/** Başlık/sekme için zil + okunmamış rozeti. */
export function NotificationsBell() {
  const { c } = useTheme();
  const n = useUnreadCount();
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={n ? `Bildirimler, ${n} okunmamış` : 'Bildirimler'}
      hitSlop={10}
      onPress={() => router.push('/bildirimler' as never)}
      style={{ padding: 6 }}
    >
      <Ionicons name={n ? 'notifications' : 'notifications-outline'} size={24} color={c.text} />
      {n ? (
        <View style={{ position: 'absolute', top: 0, right: 0, minWidth: 18, height: 18, borderRadius: 9, backgroundColor: c.danger, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 4 }}>
          <Text style={{ color: '#fff', fontSize: 11, fontWeight: '700' }}>{n > 99 ? '99+' : n}</Text>
        </View>
      ) : null}
    </Pressable>
  );
}

/** Sunucuda daha yeni APK varsa kart; yoksa hiçbir şey. */
export function AppUpdateCard() {
  const q = useAppUpdate();
  const toast = useToast();
  const v = q.data;
  if (!v?.newer || !v.apk_url) return null;
  const notifyOn = notifyCaptureEnabled();
  const viaServer = !notifyOn && v.variant === 'notify';
  const url = notifyOn && v.apk_url_notify ? v.apk_url_notify : v.apk_url;
  const hint = notifyOn ? (v.apk_url_notify ? 'Kurarken Play Protect engellerse taramayı bir kez kapat.' : 'Bu güncellemede bildirim yakalama yok.') : viaServer ? 'Bu sürüm bildirimleri yakalar. Kurarken Play Protect engellerse taramayı bir kez kapat.' : null;
  return (
    <Card>
      <Notice
        kind="info"
        icon="cloud-download-outline"
        action={<Button small kind="primary" icon="download-outline" title="APK'yı indir" onPress={() => openApk(url, (m) => toast(m, 'err'))} />}
      >
        <Txt weight="700" style={{ fontSize: font.body }}>{`Yeni sürüm var: ${v.version}`}</Txt>
        <Txt variant="small" muted>{`Yüklü: ${v.current}${v.notes ? `, ${v.notes}` : ''}`}</Txt>
        {hint ? <Txt variant="small" muted>{hint}</Txt> : null}
      </Notice>
    </Card>
  );
}
