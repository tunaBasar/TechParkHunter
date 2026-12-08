import { useState } from 'react';
import { FlatList, Linking, StyleSheet, View } from 'react-native';
import { useInfiniteQuery } from '@tanstack/react-query';
import { api } from '@/api';
import type { Company } from '@/api/schemas';
import { useRefresh } from '@/lib/hooks';
import { space } from '@/theme';
import { READABLE } from '@/lib/layout';
import { Button, Card, Empty, ErrorBox, Field, Loading, Pill, Row, Sheet, Txt, type Tone } from '@/ui';

const ST: Record<string, [string, Tone]> = { not_applied: ['Başvurulmadı', 'skip'], applied: ['Başvuruldu', 'info'], interview: ['Mülakat', 'apply'], rejected: ['Reddedildi', 'danger'] };
const PER = 30;

export default function Companies() {
  const [q, setQ] = useState('');
  const [term, setTerm] = useState('');
  const [open, setOpen] = useState<Company | null>(null);
  const list = useInfiniteQuery({
    queryKey: ['companies', term],
    queryFn: ({ pageParam }) => api.companies({ search: term || undefined, page: pageParam, per_page: PER }),
    initialPageParam: 1,
    getNextPageParam: (last, _all, page) => (last.total_pages != null && page < last.total_pages ? page + 1 : undefined),
  });
  const refresh = useRefresh(list.refetch);
  const rows = list.data?.pages.flatMap((p) => p.companies) ?? [];
  const total = list.data?.pages[0]?.total ?? 0;

  return (
    <>
      <FlatList
        data={rows}
        keyExtractor={(c) => String(c.id)}
        contentContainerStyle={styles.list}
        refreshControl={refresh}
        keyboardShouldPersistTaps="handled"
        onEndReached={() => list.hasNextPage && !list.isFetchingNextPage && list.fetchNextPage()}
        onEndReachedThreshold={0.5}
        ItemSeparatorComponent={() => <View style={{ height: space.md }} />}
        ListHeaderComponent={
          <View style={{ gap: space.sm, marginBottom: space.md }}>
            <Field label="Firma ara" value={q} onChangeText={setQ} returnKeyType="search" onSubmitEditing={() => setTerm(q.trim())} placeholder="Ad, sektör…" autoCorrect={false} />
            <Row>
              <Button small title="Ara" icon="search" kind="primary" onPress={() => setTerm(q.trim())} />
              {term ? <Button small title="Temizle" kind="ghost" onPress={() => { setQ(''); setTerm(''); }} /> : null}
            </Row>
            {list.data ? <Txt variant="tiny" muted>{`${total} firma`}</Txt> : null}
          </View>
        }
        renderItem={({ item: c }) => {
          const [l, tone] = ST[c.application_status] ?? [c.application_status || '—', 'skip'];
          return (
            <Card onPress={() => setOpen(c)} accessibilityLabel={c.name}>
              <Row style={{ alignItems: 'flex-start' }}>
                <View style={{ flex: 1 }}>
                  <Txt variant="title" numberOfLines={2}>{c.name}</Txt>
                  <Txt variant="tiny" muted>{[c.sector, c.source_name].filter(Boolean).join(' · ')}</Txt>
                </View>
                <Pill label={l} tone={tone} />
              </Row>
              {c.description ? <Txt variant="small" numberOfLines={2}>{c.description}</Txt> : null}
            </Card>
          );
        }}
        ListEmptyComponent={
          list.isLoading ? <Loading /> : list.isError ? <ErrorBox error={list.error} onRetry={() => list.refetch()} /> : <Empty icon="business-outline" title="Firma bulunamadı" />
        }
        ListFooterComponent={list.isFetchingNextPage ? <Loading rows={1} /> : undefined}
      />
      <Sheet visible={!!open} title={open?.name ?? ''} onClose={() => setOpen(null)}>
        {open ? (
          <>
            <Txt variant="small" muted>{[open.sector, open.source_name].filter(Boolean).join(' · ')}</Txt>
            {open.description ? <Txt>{open.description}</Txt> : null}
            {open.contact_email ? <Txt variant="small" selectable>{`İletişim: ${open.contact_email}`}</Txt> : null}
            {open.notes ? <Txt variant="small" muted>{open.notes}</Txt> : null}
            {open.website ? <Button title="Web sitesi" icon="open-outline" onPress={() => Linking.openURL(open.website.startsWith('http') ? open.website : `https://${open.website}`)} /> : null}
            {open.contact_email ? <Button title="Mail uygulamasında aç" icon="mail-outline" kind="ghost" onPress={() => Linking.openURL(`mailto:${open.contact_email}`)} /> : null}
          </>
        ) : null}
      </Sheet>
    </>
  );
}

const styles = StyleSheet.create({ list: { padding: space.lg, paddingBottom: space.xxl * 2, width: '100%', maxWidth: READABLE, alignSelf: 'center' } });
