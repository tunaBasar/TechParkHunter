import { memo, useCallback, useLayoutEffect, useMemo, useState } from 'react';
import { FlatList, ScrollView, StyleSheet, View } from 'react-native';
import { useNavigation, useRouter } from 'expo-router';
import { useQuery } from '@tanstack/react-query';
import { usePhoneCollect } from '@/features/phonecollect/PhoneCollect';
import { api } from '@/api';
import type { Job } from '@/api/schemas';
import { useAction, useRefresh } from '@/lib/hooks';
import { evalOf, errMsg } from '@/lib/format';
import { space } from '@/theme';
import { Button, Card, Chip, DecisionPill, Empty, ErrorBox, Field, IconButton, Loading, Notice, Row, ScoreBadge, Sheet, Txt } from '@/ui';
import { ApiError } from '@/api/client';
import { NotificationsBell } from '@/features/push';
import { useWide } from '@/lib/layout';
import { useTheme } from '@/theme';
import JobDetail from './JobDetail';

const FILTERS = [
  ['all', 'Tümü'],
  ['apply', 'Başvur'],
  ['maybe', 'Belki'],
  ['skip', 'Geç'],
  ['new', 'Yeni'],
] as const;
type Filter = (typeof FILTERS)[number][0];

export const JobCard = memo(function JobCard({ job, onPress, selected }: { job: Job; onPress: (id: string) => void; selected?: boolean }) {
  const e = evalOf(job);
  const { c } = useTheme();
  return (
    <Card onPress={() => onPress(job.id)} style={selected ? { borderColor: c.primary, borderWidth: 2 } : undefined} accessibilityLabel={`${job.title}, ${job.company}${e.score != null ? `, puan ${e.score}` : ''}`}>
      <Row style={{ alignItems: 'flex-start' }} gap={space.md}>
        <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
          <Txt variant="title" numberOfLines={2}>
            {job.title}
          </Txt>
          <Txt variant="small" muted numberOfLines={1}>
            {[job.company, job.location].filter(Boolean).join(' · ')}
          </Txt>
        </View>
        {e.score != null ? <ScoreBadge score={e.score} /> : null}
      </Row>
      <Row>
        <DecisionPill decision={e.decision} />
        <Txt variant="tiny" muted>
          {job.source}
        </Txt>
      </Row>
      {e.reason ? (
        <Txt variant="small" numberOfLines={2}>
          {e.reason}
        </Txt>
      ) : null}
    </Card>
  );
});

function AddJobSheet({ visible, onClose }: { visible: boolean; onClose: () => void }) {
  const router = useRouter();
  const [m, setM] = useState({ url: '', text: '', title: '', company: '', location: '' });
  const [err, setErr] = useState('');
  const add = useAction(api.jobs.manual, {
    invalidate: [['jobs']],
    onSuccess: (r) => {
      onClose();
      setM({ url: '', text: '', title: '', company: '', location: '' });
      router.push({ pathname: '/ilan/[id]', params: { id: r.id } });
    },
    onError: (e) => {
      setErr(errMsg(e));
      return true;
    },
  });
  const submit = () => {
    setErr('');
    if (!m.url.trim() && !m.text.trim()) return setErr('Bir link ya da ilan metni yapıştır.');
    const t = (s: string) => s.trim() || undefined;
    add.mutate({ url: t(m.url), text: t(m.text), title: t(m.title), company: t(m.company), location: t(m.location) });
  };
  return (
    <Sheet visible={visible} title="İlan ekle" onClose={onClose}>
      <Field label="İlan linki" hint="LinkedIn, Kariyer.net vb." value={m.url} onChangeText={(url) => setM({ ...m, url })} keyboardType="url" autoCapitalize="none" placeholder="https://" />
      <Field label="ya da ilan metni" multiline value={m.text} onChangeText={(text) => setM({ ...m, text })} />
      <Field label="Başlık (isteğe bağlı)" value={m.title} onChangeText={(title) => setM({ ...m, title })} />
      <Field label="Şirket (isteğe bağlı)" value={m.company} onChangeText={(company) => setM({ ...m, company })} />
      <Field label="Konum (isteğe bağlı)" value={m.location} onChangeText={(location) => setM({ ...m, location })} />
      {err ? <Notice kind="err">{err}</Notice> : null}
      <Button title="Ekle ve incele" kind="primary" icon="add" busy={add.isPending} onPress={submit} />
    </Sheet>
  );
}

export default function Feed() {
  const router = useRouter();
  const navigation = useNavigation();
  const [f, setF] = useState<Filter>('all');
  const [adding, setAdding] = useState(false);
  const [noProv, setNoProv] = useState(false);
  const { c } = useTheme();
  const jobs = useQuery({ queryKey: ['jobs'], queryFn: () => api.jobs.list({ limit: 100 }) });
  const providers = useQuery({ queryKey: ['providers'], queryFn: api.ai.providers });
  const refresh = useRefresh(jobs.refetch);

  const phone = usePhoneCollect();
  const collect = useAction(() => {
    // Telefon toplayıcısı (Indeed) arka planda; sunucu toplaması beklenir.
    void phone.run(true);
    return api.jobs.collect();
  }, {
    ok: (r) => `Toplama tamamlandı${r.new != null ? `: ${r.new} yeni ilan` : ''}.`,
    invalidate: [['jobs']],
  });
  const reeval = useAction(() => api.jobs.evaluateAll({ force: true, limit: 50 }), {
    ok: 'Yeniden değerlendirme tamamlandı.',
    invalidate: [['jobs']],
    onError: (e) => {
      if (e instanceof ApiError && e.status === 409) {
        setNoProv(true);
        return true;
      }
    },
  });

  const { isPending: collecting, mutate: runCollect } = collect;
  useLayoutEffect(() => {
    navigation.setOptions({
      headerRight: () => (
        <Row gap={0} style={{ marginRight: space.sm }}>
          <IconButton icon="add-circle-outline" label="İlan ekle" onPress={() => setAdding(true)} />
          <IconButton icon="cloud-download-outline" label="İlanları şimdi topla" busy={collecting || phone.running} onPress={() => runCollect(undefined)} />
          <NotificationsBell />
        </Row>
      ),
    });
  }, [navigation, collecting, runCollect]);

  const rows = useMemo(() => {
    const all = jobs.data?.jobs ?? [];
    return all.filter((j) => {
      const d = evalOf(j).decision;
      if (f === 'all') return j.status !== 'skipped' || d === 'skip';
      if (f === 'new') return j.status === 'new' && !d;
      return d === f;
    });
  }, [jobs.data, f]);

  const wide = useWide();
  const [selected, setSelected] = useState<string | null>(null);
  const sel = wide ? (rows.find((j) => j.id === selected)?.id ?? rows[0]?.id ?? null) : null;
  const open = useCallback(
    (id: string) => (wide ? setSelected(id) : router.push({ pathname: '/ilan/[id]', params: { id } })),
    [router, wide],
  );
  const renderItem = useCallback(({ item }: { item: Job }) => <JobCard job={item} onPress={open} selected={item.id === sel} />, [open, sel]);

  const header = (
    <View style={{ gap: space.md, marginBottom: space.md }}>
      {providers.data && providers.data.length === 0 ? (
        <Notice kind="warn" action={<Button small title="Sağlayıcı ekle" onPress={() => router.push('/saglayicilar')} />}>
          Henüz yapay zeka sağlayıcısı yok, ilanlar değerlendirilemez.
        </Notice>
      ) : null}
      {noProv ? (
        <Notice kind="warn" action={<Button small title="Sağlayıcılar" onPress={() => router.push('/saglayicilar')} />}>
          Değerlendirme için sağlayıcı atanmamış.
        </Notice>
      ) : null}
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.chips} accessibilityRole="tablist">
        {FILTERS.map(([k, l]) => (
          <Chip key={k} label={l} selected={f === k} onPress={() => setF(k)} />
        ))}
        <Chip label={reeval.isPending ? 'Değerlendiriliyor…' : 'Yeniden değerlendir'} icon="sparkles-outline" onPress={() => !reeval.isPending && reeval.mutate(undefined)} />
      </ScrollView>
      {jobs.data ? (
        <Txt variant="tiny" muted>
          {rows.length} / {jobs.data.total} ilan
        </Txt>
      ) : null}
    </View>
  );

  const list = (
      <FlatList
        data={jobs.isLoading || jobs.isError ? [] : rows}
        keyExtractor={(j) => j.id}
        renderItem={renderItem}
        contentContainerStyle={styles.list}
        ItemSeparatorComponent={Sep}
        ListHeaderComponent={header}
        refreshControl={refresh}
        initialNumToRender={8}
        windowSize={7}
        ListEmptyComponent={
          jobs.isLoading ? (
            <Loading />
          ) : jobs.isError ? (
            <ErrorBox error={jobs.error} onRetry={() => jobs.refetch()} />
          ) : (
            <Empty
              icon="file-tray-outline"
              title="Bu filtrede ilan yok"
              action={<Button title="Şimdi topla" icon="cloud-download-outline" busy={collect.isPending} onPress={() => collect.mutate(undefined)} />}
            >
              Yeni ilanlar günde üç kez toplanır. İstersen hemen toplatabilirsin.
            </Empty>
          )
        }
      />
  );

  return (
    <>
      {wide ? (
        <View style={styles.split}>
          <View style={[styles.master, { borderColor: c.border }]}>{list}</View>
          <View style={{ flex: 1 }}>
            {sel ? <JobDetail key={sel} id={sel} embedded onSkipped={() => setSelected(null)} /> : <Empty icon="document-text-outline" title="Bir ilan seç">Soldaki listeden bir ilana dokun.</Empty>}
          </View>
        </View>
      ) : (
        list
      )}
      <AddJobSheet visible={adding} onClose={() => setAdding(false)} />
    </>
  );
}

const Sep = () => <View style={{ height: space.md }} />;
const styles = StyleSheet.create({
  list: { padding: space.lg, paddingBottom: space.xxl * 2 },
  chips: { gap: space.sm, paddingRight: space.lg },
  split: { flex: 1, flexDirection: 'row' },
  master: { width: 440, borderRightWidth: StyleSheet.hairlineWidth },
});
