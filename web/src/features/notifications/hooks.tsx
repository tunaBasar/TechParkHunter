import { Pressable, Text, View } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { router } from 'expo-router';
import { useQuery } from '@tanstack/react-query';
import { useAuth } from '@/lib/auth';
import { useTheme } from '@/theme';
import { notifApi } from './api';
import { routeFor } from './links';

export const NOTIF_KEY = ['notifications'] as const;
const POLL_MS = 60_000;

/** Bildirim kutusu (sekme öndeyken 60 sn'de bir yoklanır). */
export function useNotifications(enabled = true) {
  return useQuery({
    queryKey: NOTIF_KEY,
    queryFn: () => notifApi.list({ limit: 100 }),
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

export function openRoute(data: unknown) {
  const r = routeFor(data);
  if (r) router.push(r as never);
}

/** Başlık için zil + okunmamış rozeti. */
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
