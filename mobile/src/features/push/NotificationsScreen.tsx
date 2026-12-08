import { useCallback, useEffect } from 'react';
import { AppState } from 'react-native';
import { useFocusEffect } from 'expo-router';
import { FlatList, Pressable, RefreshControl, View } from 'react-native';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Ionicons } from '@expo/vector-icons';
import { Button, Empty, ErrorBox, Loading, Txt } from '@/ui';
import { fmtDateTime } from '@/lib/format';
import { radius, space, useTheme } from '@/theme';
import { pushApi, type NotificationItem } from './api';
import { AppUpdateCard, PushStatusRow } from './components';
import { routeFor } from './links';
import { NOTIF_KEY, openRoute, setViewingNotifications, useNotifications } from './usePush';

export default function NotificationsScreen() {
  const { c } = useTheme();
  const qc = useQueryClient();
  const q = useNotifications();
  // Ekran öndeyken açıksa kullanıcı listeyi görüyor: imleç ilerler, yerel bildirim gösterilmez.
  useFocusEffect(
    useCallback(() => {
      setViewingNotifications(AppState.currentState === 'active');
      const sub = AppState.addEventListener('change', (st) => setViewingNotifications(st === 'active'));
      return () => {
        sub.remove();
        setViewingNotifications(false);
      };
    }, []),
  );
  useEffect(() => () => setViewingNotifications(false), []);
  const read = useMutation({
    mutationFn: (ids: (number | string)[]) => pushApi.markRead(ids),
    onMutate: (ids) => {
      const now = new Date().toISOString();
      qc.setQueryData<NotificationItem[]>(NOTIF_KEY, (l) => l?.map((n) => (ids.includes(n.id) ? { ...n, read_at: n.read_at ?? now } : n)));
    },
    onSettled: () => qc.invalidateQueries({ queryKey: NOTIF_KEY }),
  });
  const unread = (q.data ?? []).filter((n) => !n.read_at).map((n) => n.id);
  const onOpen = useCallback(
    (n: NotificationItem) => {
      if (!n.read_at) read.mutate([n.id]);
      openRoute(n.url);
    },
    [read],
  );

  return (
    <FlatList
      style={{ flex: 1, backgroundColor: c.bg }}
      contentContainerStyle={{ padding: space.lg, gap: space.sm }}
      data={q.data ?? []}
      keyExtractor={(n) => String(n.id)}
      refreshControl={<RefreshControl refreshing={q.isRefetching} onRefresh={() => void q.refetch()} />}
      ListHeaderComponent={
        <View style={{ gap: space.sm, marginBottom: space.sm }}>
          <AppUpdateCard />
          <PushStatusRow />
          {unread.length ? <Button small icon="checkmark-done" title={`Tümünü okundu say (${unread.length})`} onPress={() => read.mutate(unread)} /> : null}
          {q.isError ? <ErrorBox error={q.error} onRetry={() => q.refetch()} /> : null}
        </View>
      }
      ListEmptyComponent={q.isLoading ? <Loading /> : <Empty icon="notifications-off-outline" title="Bildirim yok">Form hazır olunca, onay beklerken ya da bir sorun çıkınca burada görünür.</Empty>}
      renderItem={({ item: n }) => {
        const go = !!routeFor(n.url);
        return (
          <Pressable
            accessibilityRole="button"
            accessibilityLabel={`${n.read_at ? '' : 'Okunmamış. '}${n.title}. ${n.body}`}
            onPress={() => onOpen(n)}
            style={({ pressed }) => ({
              flexDirection: 'row',
              gap: space.md,
              padding: space.md,
              borderRadius: radius.md,
              borderWidth: 1,
              borderColor: n.read_at ? c.border : c.primary,
              backgroundColor: pressed ? c.surface2 : n.read_at ? c.surface : c.primarySoft,
            })}
          >
            <View style={{ width: 8, height: 8, borderRadius: 4, marginTop: 7, backgroundColor: n.read_at ? 'transparent' : c.primary }} />
            <View style={{ flex: 1, gap: 2 }}>
              <Txt weight="700">{n.title || 'Bildirim'}</Txt>
              {n.body ? <Txt variant="small">{n.body}</Txt> : null}
              <Txt variant="tiny" muted>{fmtDateTime(n.created_at)}</Txt>
            </View>
            {go ? <Ionicons name="chevron-forward" size={20} color={c.muted} style={{ alignSelf: 'center' }} /> : null}
          </Pressable>
        );
      }}
    />
  );
}
