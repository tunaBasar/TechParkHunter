import { memo, useCallback, useLayoutEffect, useMemo, useState } from 'react';
import { FlatList, Pressable, ScrollView, StyleSheet, TextInput, View } from 'react-native';
import { useNavigation, useRouter } from 'expo-router';
import { useQuery } from '@tanstack/react-query';
import { useSearchRun } from '@/features/search/SearchRun';
import { STOPPED_TEXT, savedWaitingText, searchLine, stopMode } from '@/features/search/machine';
import { api } from '@/api';
import type { Job } from '@/api/schemas';
import { useAction, useRefresh } from '@/lib/hooks';
import { cardModel, evalOf, errMsg, fitSort, isOutdated, meta, isToday } from '@/lib/format';
import { family, font, radius, space } from '@/theme';
import { CompanyLogo } from '@/ui/CompanyLogo';
import { REMOTE, cityChips, filterJobs, jobKind, salaryText, workMode } from '@/lib/jobView';
import { useSearchPlan } from '@/features/searchplan/SearchPlanCard';
import { Button, Chip, Empty, ErrorBox, Field, IconButton, Loading, Notice, Row, Score, Sheet, Txt } from '@/ui';
import { ApiError } from '@/api/client';
import { NotificationsBell } from '@/features/push';
import { Ionicons } from '@expo/vector-icons';
import { summaryLines, useActivity, useAiName } from '@/lib/ai';
import { NoPlanLine } from '@/features/searchplan/SearchPlanCard';
import Intro from './Intro';
import { useWide } from '@/lib/layout';
import { useTheme } from '@/theme';
import JobDetail from './JobDetail';
import BatchCard from '@/features/batch/BatchCard';

/** Liste puana göre: sunucu `sort=fit` tanımıyorsa (eski sürüm) parametresiz ister; sıra istemcide de kurulur. */
export async function listByFit(limit: number) {
  try {
    return await api.jobs.list({ limit, sort: 'fit' });
  } catch (e) {
    if (e instanceof ApiError && [400, 404, 422].includes(e.status)) return api.jobs.list({ limit });
    throw e;
  }
}

const FILTERS = [
  ['top', 'Önerilen'],
  ['new', 'Puanlanmamış'],
  ['all', 'Hepsi'],
] as const;
type Filter = (typeof FILTERS)[number][0];

/** Akış satırı: solda puan, sağda başlık, şirket ve neden uygun olduğu tek satırda. */
/** Sağlayıcı sorunu satırı: sunucu notu varsa o, yoksa eski metin. Kullanım sınırı bağlantı hatası değildir (muted). */
export function ProviderNote({ provider, ai }: { provider: { note?: string | null; resets_at?: string | null }; ai: string }) {
  const limited = !!provider.resets_at;
  return (
    <Txt variant="small" color={limited ? 'muted' : 'danger'}>
      {provider.note || `${ai} bağlanamadı. Sağlayıcıları kontrol et.`}
    </Txt>
  );
}

/** Süren yapay zeka işinin yanında küçük Durdur. */
export function StopLink({ busy, onPress }: { busy?: boolean; onPress: () => void }) {
  return (
    <Pressable accessibilityRole="button" accessibilityLabel="Durdur" disabled={busy} onPress={onPress} hitSlop={8}>
      <Txt variant="small" color={busy ? 'faint' : 'danger'} weight="600">
        Durdur
      </Txt>
    </Pressable>
  );
}

/** Eski puan satırı: "N ilanı yeniden puanla"; sürerken "Yeniden puanlanıyor" ve Durdur (tekrar basılamaz). */
export function RescoreLine(p: { outdated: number; busy: boolean; msg: string; canStop: boolean; stopping: boolean; onRescore: () => void; onStop: () => void }) {
  if (!(p.outdated > 0 || p.busy || p.msg)) return null;
  return (
    <View style={{ gap: 4, paddingHorizontal: space.xs }}>
      {p.busy ? (
        <Row gap={space.sm}>
          <Txt variant="small" muted>
            Yeniden puanlanıyor
          </Txt>
          {p.canStop ? <StopLink busy={p.stopping} onPress={p.onStop} /> : null}
        </Row>
      ) : p.outdated > 0 ? (
        <Pressable accessibilityRole="button" onPress={p.onRescore} hitSlop={8} style={{ alignSelf: 'flex-start' }}>
          <Txt variant="small" color="primary" weight="600">{`${p.outdated} ilanı yeniden puanla`}</Txt>
        </Pressable>
      ) : null}
      {p.msg ? <Txt variant="small" color="muted">{p.msg}</Txt> : null}
    </View>
  );
}

/** İlan kartı çipi: yumuşak zemin, koyu yazı. */
export function CardChip({ label, tone }: { label: string; tone: 'primary' | 'pink' | 'apply' | 'maybe' }) {
  const { c } = useTheme();
  const [bg, fg] = {
    primary: [c.primarySoft, c.onPrimarySoft],
    pink: [c.pinkBg, c.pink],
    apply: [c.applyBg, c.apply],
    maybe: [c.maybeBg, c.maybe],
  }[tone];
  return (
    <View style={[styles.cardChip, { backgroundColor: bg }]}>
      <Txt variant="tiny" weight="500" style={{ color: fg }}>{label}</Txt>
    </View>
  );
}

const MODE_TONE = { Uzaktan: 'apply', Hibrit: 'pink', Ofis: 'maybe' } as const;

export const JobCard = memo(function JobCard({ job, onPress, selected }: { job: Job; onPress: (id: string) => void; selected?: boolean }) {
  const m = cardModel(job);
  const { c } = useTheme();
  const mode = workMode(job);
  const kind = jobKind(job);
  const salary = salaryText(job);
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={`${m.title || 'Başlıksız ilan'}, ${m.company || 'şirket adı yok'}, ${m.site}${salary ? `, maaş ${salary}` : ''}${m.score != null ? `, puan ${m.score}` : ''}`}
      onPress={() => onPress(job.id)}
      style={({ pressed, hovered }: { pressed: boolean; hovered?: boolean }) => [
        styles.row,
        { backgroundColor: selected || pressed || hovered ? c.surface2 : c.surface, borderColor: selected ? c.primary : c.border },
      ]}
    >
      <CompanyLogo company={m.company} domain={job.company_domain} size={44} />
      <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
        <Txt variant="title" weight="600" numberOfLines={2} color={m.title ? 'text' : 'faint'}>
          {m.title || 'Başlık yok'}
        </Txt>
        <Txt variant="small" numberOfLines={1} color={m.company ? 'muted' : 'faint'}>
          {m.company || 'Şirket adı yok'}
        </Txt>
        <Txt variant="small" color="muted" numberOfLines={1}>
          {meta(m.location, m.site, m.when)}
        </Txt>
        {salary ? (
          <Txt variant="small" weight="600" color="primary" numberOfLines={1} style={{ marginTop: 2 }}>
            {salary}
          </Txt>
        ) : null}
        {m.atsText ? (
          <Txt variant="small" color="muted" numberOfLines={1}>
            {m.atsText}
            {m.atsPotential ? <Txt variant="small" weight="600" color="primary">{` ${m.atsPotential}`}</Txt> : null}
          </Txt>
        ) : null}
        {mode || kind ? (
          <View style={styles.cardChips}>
            {kind ? <CardChip label={kind} tone="primary" /> : null}
            {mode ? <CardChip label={mode} tone={MODE_TONE[mode]} /> : null}
          </View>
        ) : null}
        {m.prefilter ? (
          <Txt variant="small" color="faint" numberOfLines={1} style={{ marginTop: 2 }}>
            {m.why ? `Elendi: ${m.why}` : 'Elendi'}
          </Txt>
        ) : m.evaluated ? (
          m.why ? (
            <Txt variant="small" numberOfLines={1} style={{ marginTop: 2 }}>
              {m.why}
            </Txt>
          ) : null
        ) : (
          <Txt variant="small" color="faint" style={{ marginTop: 2 }}>
            Değerlendiriliyor
          </Txt>
        )}
      </View>
      {m.evaluated && !m.prefilter ? <Score score={m.score} /> : null}
    </Pressable>
  );
});

const KIND_COLOR: Record<string, 'apply' | 'maybe' | 'primary' | 'stageApplied' | 'faint'> = { recommended: 'apply', packet_ready: 'apply', packet_generating: 'maybe', applied: 'stageApplied', approvals: 'maybe', evaluated: 'primary', collected: 'primary', prefiltered: 'faint' };

type Item = { k: 'h'; label: string; n: number } | { k: 'j'; job: Job };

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
    if (!m.url.trim() && !m.text.trim()) return setErr('Link ya da ilan metni gerekli.');
    const t = (s: string) => s.trim() || undefined;
    add.mutate({ url: t(m.url), text: t(m.text), title: t(m.title), company: t(m.company), location: t(m.location) });
  };
  return (
    <Sheet visible={visible} title="İlan ekle" onClose={onClose}>
      <Field label="İlan linki" value={m.url} onChangeText={(url) => setM({ ...m, url })} keyboardType="url" autoCapitalize="none" placeholder="https://" />
      <Field label="Ya da ilan metni" multiline value={m.text} onChangeText={(text) => setM({ ...m, text })} />
      <Field label="Başlık" value={m.title} onChangeText={(title) => setM({ ...m, title })} />
      <Field label="Şirket" value={m.company} onChangeText={(company) => setM({ ...m, company })} />
      <Field label="Konum" value={m.location} onChangeText={(location) => setM({ ...m, location })} />
      {err ? <Notice kind="err">{err}</Notice> : null}
      <Button title="Ekle" kind="primary" icon="add" busy={add.isPending} onPress={submit} />
    </Sheet>
  );
}

export default function Feed() {
  const router = useRouter();
  const navigation = useNavigation();
  const [f, setF] = useState<Filter>('top');
  const [query, setQuery] = useState('');
  const [place, setPlace] = useState<string | null>(null);
  const plan = useSearchPlan();
  const settingsQ = useQuery({ queryKey: ['settings'], queryFn: api.settings.get, retry: false });
  const cities = useMemo(() => cityChips(plan.data, settingsQ.data), [plan.data, settingsQ.data]);
  const [adding, setAdding] = useState(false);
  const [noProv, setNoProv] = useState(false);
  const { c } = useTheme();
  const jobs = useQuery({ queryKey: ['jobs'], queryFn: () => listByFit(100) });
  const stats = useQuery({
    queryKey: ['jobs', 'eval-stats'],
    queryFn: api.jobs.evalStats,
    retry: false,
    // Sunucuda puanlama sürüyorsa Durdur görünür kalsın ve bitince kalksın.
    refetchInterval: (q) => (q.state.data?.evaluating ? 5000 : false),
  });
  const providers = useQuery({ queryKey: ['providers'], queryFn: api.ai.providers });
  const activity = useActivity();
  const ai = useAiName();
  const queue = useQuery({ queryKey: ['queue', 'email'], queryFn: () => api.queue.list('email'), enabled: activity.data === null, retry: false });
  const refresh = useRefresh(() => Promise.all([jobs.refetch(), activity.refetch()]));

  const search = useSearchRun();
  const [askStop, setAskStop] = useState(0);
  const onSearchStop = () => {
    if (stopMode(search.run) === 'ask') setAskStop(search.run?.collected_new ?? 0);
    else void search.stopAi();
  };
  const [outMsg, setOutMsg] = useState('');
  const rescore = useAction(() => api.jobs.evaluateOutdated(30), {
    ok: (r) => (r.skipped ? null : `${r.evaluated ?? 0} ilan yeniden puanlandı`),
    invalidate: [['jobs']],
    onSuccess: (r) => setOutMsg(r.skipped || ''),
    onError: (e) => {
      setOutMsg(errMsg(e));
      return true;
    },
  });
  const reeval = useAction(() => api.jobs.evaluateAll({ force: true, limit: 50 }), {
    ok: 'Puanlandı',
    invalidate: [['jobs']],
    onError: (e) => {
      if (e instanceof ApiError && e.status === 409) {
        setNoProv(true);
        return true;
      }
    },
  });

  useLayoutEffect(() => {
    navigation.setOptions({
      headerRight: () => (
        <Row gap={0} style={{ marginRight: space.sm }}>
          <IconButton icon="add" label="İlan ekle" onPress={() => setAdding(true)} />
          <NotificationsBell />
        </Row>
      ),
    });
  }, [navigation]);

  const rows = useMemo(() => {
    const all = jobs.data?.jobs ?? [];
    const list = all.filter((j) => {
      const d = evalOf(j).decision;
      if (f === 'all') return true;
      if (f === 'top') return (d === 'apply' || d === 'maybe') && j.status !== 'skipped' && j.status !== 'applied';
      if (f === 'new') return !d && j.status !== 'skipped';
      return d === f && j.status !== 'skipped';
    });
    return fitSort(filterJobs(list, query, place));
  }, [jobs.data, f, query, place]);
  const items = useMemo<Item[]>(() => rows.map((job): Item => ({ k: 'j', job })), [rows]);

  const wide = useWide();
  const [selected, setSelected] = useState<string | null>(null);
  const sel = wide ? (rows.find((j) => j.id === selected)?.id ?? rows[0]?.id ?? null) : null;
  const open = useCallback(
    (id: string) => (wide ? setSelected(id) : router.push({ pathname: '/ilan/[id]', params: { id } })),
    [router, wide],
  );
  const renderItem = useCallback(
    ({ item }: { item: Item }) =>
      item.k === 'h' ? (
        <Row style={[styles.group, { borderColor: c.border }]}>
          <Txt variant="small" weight="600" style={{ flex: 1 }} accessibilityRole="header">
            {item.label}
          </Txt>
          <Txt variant="small" color="faint" tabular>
            {item.n}
          </Txt>
        </Row>
      ) : (
        <JobCard job={item.job} onPress={open} selected={item.job.id === sel} />
      ),
    [open, sel, c.border],
  );
  const headline = useMemo(() => {
    const open = (jobs.data?.jobs ?? []).filter((j) => j.status !== 'skipped' && j.status !== 'applied');
    const fit = (j: Job) => evalOf(j).decision === 'apply';
    const today = open.filter((j) => isToday(j.posted_at || j.collected_at));
    const todayFit = today.filter(fit).length;
    const olderFit = open.filter((j) => fit(j) && !isToday(j.posted_at || j.collected_at)).length;
    const title = todayFit ? `${todayFit} uygun ilan` : today.length ? `Bugün ${today.length} yeni ilan` : 'Bugün yeni ilan yok';
    const sub = olderFit ? `Önceki günlerden ${olderFit} uygun ilan` : '';
    return { title, sub };
  }, [jobs.data]);

  const outdated = useMemo(() => {
    if (stats.data && typeof stats.data.outdated_evals === 'number') return stats.data.outdated_evals;
    return (jobs.data?.jobs ?? []).filter((j) => j.status !== 'skipped' && j.status !== 'applied' && isOutdated(j)).length;
  }, [stats.data, jobs.data]);
  const stopEval = async () => {
    if (await search.stopAi()) {
      setOutMsg(STOPPED_TEXT);
      void stats.refetch();
    }
  };
  const outdatedLine = (
    <RescoreLine
      outdated={outdated}
      busy={rescore.isPending || !!stats.data?.evaluating}
      msg={outMsg}
      canStop={search.stopSupported}
      stopping={search.stopping}
      onRescore={() => {
        if (rescore.isPending) return;
        setOutMsg('');
        rescore.mutate(undefined);
      }}
      onStop={() => void stopEval()}
    />
  );

  const summary = activity.data ? summaryLines(activity.data, ai) : null;
  const pending = activity.data?.pending_approvals ?? queue.data?.filter((q) => q.status === 'draft').length ?? 0;
  const line = searchLine({ error: search.error, running: search.running, run: search.run, last: activity.data?.last_run, lost: search.running && search.lost }, ai);
  const saved = savedWaitingText(activity.data?.saved_waiting, ai);
  const searchBar = (
    <View style={{ gap: space.sm, paddingHorizontal: space.xs }}>
      <Button
        title={search.running ? 'Aranıyor' : 'Ara'}
        kind="primary"
        icon="search"
        busy={search.running}
        disabled={search.running}
        onPress={search.start}
        style={{ alignSelf: 'flex-start' }}
      />
      {line ? (
        <Row gap={space.sm} style={{ alignItems: 'flex-start' }}>
          <Txt variant="small" color={line.failed ? 'danger' : 'muted'} numberOfLines={2} style={{ flex: 1 }}>
            {line.text}
          </Txt>
          {search.running && search.stopSupported ? <StopLink busy={search.stopping} onPress={onSearchStop} /> : null}
        </Row>
      ) : null}
      <Sheet visible={askStop > 0} title={`${askStop} ilan toplandı`} onClose={() => setAskStop(0)}>
        <Button
          title="Puanla"
          kind="primary"
          onPress={() => {
            setAskStop(0);
            void search.scoreCollected();
          }}
        />
        <Button
          title="Durdur"
          kind="danger"
          onPress={() => {
            setAskStop(0);
            void search.stopAi();
          }}
        />
        <Button title="Vazgeç" kind="ghost" onPress={() => setAskStop(0)} />
      </Sheet>
      {saved && !search.running ? <Txt variant="small" muted numberOfLines={1}>{saved}</Txt> : null}
    </View>
  );
  const header = (
    <View style={{ gap: space.xl, marginBottom: space.md }}>
      {summary ? (
        <View style={{ gap: space.sm, paddingHorizontal: space.xs }} accessibilityRole="summary">
          <Txt variant="h1">{summary.title}</Txt>
          {summary.detail ? <Txt muted>{summary.detail}</Txt> : null}
          {activity.data?.items.some((x) => x.kind !== 'approvals') ? (
            <View style={{ gap: space.xs, marginTop: space.sm }}>
              {activity.data.items.filter((x) => x.kind !== 'approvals').slice(0, 4).map((it, i) => (
                <Pressable
                  key={`${it.kind}-${i}`}
                  disabled={!it.job_id}
                  accessibilityRole={it.job_id ? 'link' : 'text'}
                  onPress={() => it.job_id && open(it.job_id)}
                  style={{ flexDirection: 'row', gap: space.sm, alignItems: 'center', minHeight: 28 }}
                >
                  <View style={{ width: 6, height: 6, borderRadius: 3, backgroundColor: KIND_COLOR[it.kind] ? c[KIND_COLOR[it.kind]] : c.faint }} />
                  <Txt variant="small" style={{ flex: 1 }} numberOfLines={1}>{it.text}</Txt>
                  {it.job_id ? <Ionicons name="chevron-forward" size={14} color={c.faint} /> : null}
                </Pressable>
              ))}
            </View>
          ) : null}
          <NoPlanLine />
          {activity.data?.provider && !activity.data.provider.ok ? <ProviderNote provider={activity.data.provider} ai={ai} /> : null}
        </View>
      ) : (
        <View style={{ gap: space.sm, paddingHorizontal: space.xs }}>
          <Txt variant="h1">{headline.title}</Txt>
          {headline.sub ? <Txt muted>{headline.sub}</Txt> : null}
          <NoPlanLine />
        </View>
      )}
      <BatchCard />
      {searchBar}
      {providers.data && providers.data.length === 0 ? (
        <Notice kind="warn" action={<Button small title="Bağla" onPress={() => router.push('/saglayicilar')} />}>
          Yapay zeka bağlı değil
        </Notice>
      ) : null}
      {noProv && providers.data?.length !== 0 ? (
        <Notice kind="warn" action={<Button small title="Bağla" onPress={() => router.push('/saglayicilar')} />}>
          Yapay zeka bağlı değil
        </Notice>
      ) : null}
      {pending ? (
        <Pressable
          accessibilityRole="button"
          onPress={() => router.push('/onay' as never)}
          style={({ pressed }) => [styles.pending, { backgroundColor: pressed ? c.surface2 : c.surface, borderColor: c.border }]}
        >
          <View style={{ flex: 1, gap: 2 }}>
            <Txt weight="600">{`${pending} taslak onay bekliyor`}</Txt>
            <Txt variant="small" muted>İK'ya e-posta ve LinkedIn daveti</Txt>
          </View>
          <Ionicons name="chevron-forward" size={18} color={c.faint} />
        </Pressable>
      ) : null}
      <View style={{ gap: space.md }}>
        <Txt variant="title" style={{ paddingHorizontal: space.xs }}>Önerilen ilanlar</Txt>
        {outdatedLine}
        <View style={[styles.search, { backgroundColor: c.surface, borderColor: c.border }]}>
          <Ionicons name="search" size={18} color={c.muted} />
          <TextInput
            value={query}
            onChangeText={setQuery}
            placeholder="İlan, firma ya da konum ara"
            placeholderTextColor={c.faint}
            accessibilityLabel="İlan ara"
            returnKeyType="search"
            autoCorrect={false}
            style={{ flex: 1, color: c.text, fontFamily: family['400'], fontSize: font.body, paddingVertical: space.sm }}
          />
          {query ? <IconButton icon="close-circle" label="Aramayı temizle" color="faint" onPress={() => setQuery('')} /> : null}
        </View>
        <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.chips} accessibilityLabel="Konum">
          {[null, ...cities, REMOTE].map((p) => (
            <Chip key={p ?? 'all'} label={p ?? 'Tümü'} selected={place === p} onPress={() => setPlace(p)} />
          ))}
        </ScrollView>
        <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.chips} accessibilityRole="tablist">
          {FILTERS.map(([k, l]) => (
            <Chip key={k} label={l} selected={f === k} onPress={() => setF(k)} />
          ))}
        </ScrollView>
      </View>
    </View>
  );

  const list = (
      <FlatList
        data={jobs.isLoading || jobs.isError ? [] : items}
        keyExtractor={(it) => (it.k === 'h' ? `h-${it.label}` : it.job.id)}
        renderItem={renderItem}
        contentContainerStyle={styles.list}
        ListHeaderComponent={header}
        refreshControl={refresh}
        initialNumToRender={10}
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
              action={f === 'new' ? <Button small kind="ghost" title="Hepsini puanla" busy={reeval.isPending} onPress={() => reeval.mutate(undefined)} /> : undefined}
            />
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
            {sel ? <JobDetail key={sel} id={sel} embedded onSkipped={() => setSelected(null)} /> : <Empty icon="document-text-outline" title="İlan seçilmedi" />}
          </View>
        </View>
      ) : (
        list
      )}
      <AddJobSheet visible={adding} onClose={() => setAdding(false)} />
      <Intro />
    </>
  );
}

const styles = StyleSheet.create({
  list: { paddingHorizontal: space.lg, paddingTop: space.lg, paddingBottom: space.xxl * 2, width: '100%', maxWidth: 760, alignSelf: 'center' },
  chips: { gap: space.sm, paddingHorizontal: space.xs },
  split: { flex: 1, flexDirection: 'row' },
  master: { width: 420, borderRightWidth: StyleSheet.hairlineWidth },
  pending: { flexDirection: 'row', alignItems: 'center', gap: space.md, padding: space.lg, borderRadius: 12, borderWidth: StyleSheet.hairlineWidth },
  row: { flexDirection: 'row', alignItems: 'flex-start', gap: space.md, padding: space.md, marginBottom: space.sm, borderRadius: radius.md, borderWidth: StyleSheet.hairlineWidth },
  cardChips: { flexDirection: 'row', flexWrap: 'wrap', gap: space.xs, marginTop: space.xs },
  cardChip: { paddingHorizontal: space.sm, paddingVertical: 2, borderRadius: radius.pill },
  search: { flexDirection: 'row', alignItems: 'center', gap: space.sm, paddingHorizontal: space.md, minHeight: 44, borderRadius: radius.md, borderWidth: StyleSheet.hairlineWidth },
  group: { paddingTop: space.lg, paddingBottom: space.xs, paddingHorizontal: space.xs, borderBottomWidth: StyleSheet.hairlineWidth, marginBottom: space.xs },
});
