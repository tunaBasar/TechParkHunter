import { memo, useCallback, useState } from 'react';
import { FlatList, StyleSheet, View } from 'react-native';
import { useQuery } from '@tanstack/react-query';
import { api } from '@/api';
import type { Application } from '@/api/schemas';
import { openCv } from '@/lib/cvCache';
import { errMsg, fmtDate } from '@/lib/format';
import { useRefresh } from '@/lib/hooks';
import { space } from '@/theme';
import { READABLE } from '@/lib/layout';
import { Button, Card, Empty, ErrorBox, Loading, Pill, Row, Txt, type Tone } from '@/ui';
import { useToast } from '@/ui/Toast';

// Gerçek backend serbest metin `status` tutar (içe aktarılanlarda Türkçe değerler de var).
const STATUS: Record<string, [string, Tone]> = {
  applied: ['Başvuruldu', 'info'],
  'gönderildi': ['Gönderildi', 'info'],
  sent: ['Gönderildi', 'info'],
  interview: ['Mülakat', 'apply'],
  'mülakat': ['Mülakat', 'apply'],
  offer: ['Teklif', 'apply'],
  rejected: ['Reddedildi', 'danger'],
  'reddedildi': ['Reddedildi', 'danger'],
  packet_ready: ['Paket hazır', 'maybe'],
  shortlisted: ['Listede', 'info'],
  skipped: ['Geçildi', 'skip'],
};
export const statusOf = (s: string): [string, Tone] => STATUS[s.toLowerCase()] ?? [s || 'Bilinmiyor', 'skip'];

const AppCard = memo(function AppCard({ a, onCv, busy }: { a: Application; onCv: (a: Application) => void; busy: boolean }) {
  const [label, tone] = statusOf(a.status);
  return (
    <Card>
      <Row style={{ alignItems: 'flex-start' }}>
        <View style={{ flex: 1, minWidth: 0 }}>
          <Txt variant="title" numberOfLines={2}>
            {a.title || a.position || 'Pozisyon belirtilmemiş'}
          </Txt>
          <Txt variant="small" muted numberOfLines={2}>
            {a.company}
          </Txt>
        </View>
        <Pill label={label} tone={tone} />
      </Row>
      <Row>
        <Txt variant="tiny" muted style={{ flex: 1 }}>
          {[a.channel, a.location, a.applied_at ? fmtDate(a.applied_at) : ''].filter(Boolean).join(' · ')}
        </Txt>
        {a.packet_id ? <Button small title="CV" icon="document-text-outline" busy={busy} onPress={() => onCv(a)} /> : null}
      </Row>
      {a.notes ? (
        <Txt variant="small" muted numberOfLines={3}>
          {a.notes}
        </Txt>
      ) : null}
    </Card>
  );
});

export default function Applications() {
  const toast = useToast();
  const q = useQuery({ queryKey: ['applications'], queryFn: api.applications });
  const settings = useQuery({ queryKey: ['settings'], queryFn: api.settings.get });
  const refresh = useRefresh(q.refetch);
  const [busy, setBusy] = useState<string | number | null>(null);
  const limit = settings.data?.phone_cv_cache;

  const onCv = useCallback(
    async (a: Application) => {
      if (!a.packet_id) return;
      setBusy(a.id);
      try {
        const r = await openCv(a.packet_id, `CV - ${a.company} - ${a.position}`.slice(0, 80), limit);
        if (r.cached) toast('CV telefondaki önbellekten açıldı.');
      } catch (e) {
        toast(errMsg(e), 'err');
      } finally {
        setBusy(null);
      }
    },
    [toast, limit],
  );

  return (
    <FlatList
      data={q.data ?? []}
      keyExtractor={(a) => String(a.id)}
      renderItem={({ item }) => <AppCard a={item} onCv={onCv} busy={busy === item.id} />}
      contentContainerStyle={styles.list}
      ItemSeparatorComponent={() => <View style={{ height: space.md }} />}
      refreshControl={refresh}
      ListHeaderComponent={q.data?.length ? <Txt variant="tiny" muted style={{ marginBottom: space.sm }}>{q.data.length} başvuru</Txt> : undefined}
      ListEmptyComponent={
        q.isLoading ? (
          <Loading />
        ) : q.isError ? (
          <ErrorBox error={q.error} onRetry={() => q.refetch()} />
        ) : (
          <Empty icon="briefcase-outline" title="Henüz başvuru yok">
            Başvurduğun ya da içe aktardığın başvurular burada listelenir.
          </Empty>
        )
      }
    />
  );
}

const styles = StyleSheet.create({ list: { padding: space.lg, paddingBottom: space.xxl * 2, width: '100%', maxWidth: READABLE, alignSelf: 'center' } });
