/**
 * Toplu başvuru ekranı (/toplu): açık partinin ilanlarını sırayla uygulama içi tarayıcıda açar.
 * Motor yalnız form tamamsa ve otomatik gönderim açıksa gönderir; değilse Gönder'e kullanıcı basar.
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { ActivityIndicator, StyleSheet, View } from 'react-native';
import { Stack as RouterStack, router } from 'expo-router';
import { useQueryClient } from '@tanstack/react-query';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import BrowserScreen, { type BatchBrowserEvent, type BatchMode } from '@/features/browser/BrowserScreen';
import { Button, Empty, Loading, Row, Txt } from '@/ui';
import { space, useTheme } from '@/theme';
import { batchApi, type Batch } from './api';
import { counter, needsCoverLetter, needsLine, start, step, summaryText, type Report, type RunEvent, type RunState } from './machine';

/** "Ön yazı yaz": yalnız o ilanın cover_letter görevi. Hata metni ya da null (başarılı). */
export async function writeCoverLetter(jobId: string): Promise<string | null> {
  const r = await batchApi.coverLetter(jobId);
  if (r.ok) return null;
  if (r.status === 409 && r.detail) return r.detail;
  if (r.status === 404) return 'Sunucu ön yazı yazmayı desteklemiyor';
  return 'Ön yazı yazılamadı';
}

/** Bekleyen öğenin satırı: engeller ve zorunlu ön yazı engelinde "Ön yazı yaz". */
export function NeedsUserLine({ text, cover, busy, error, onWrite }: { text: string; cover: boolean; busy?: boolean; error?: string | null; onWrite: () => void }) {
  return (
    <View style={{ gap: space.xs }} testID="batch-needs">
      <Row>
        <Txt variant="small" color="maybe" weight="600" numberOfLines={1} style={{ flex: 1 }}>
          {text}
        </Txt>
        {cover ? <Button small kind="primary" title="Ön yazı yaz" busy={busy} disabled={busy} onPress={onWrite} /> : null}
      </Row>
      {error ? <Txt variant="small" color="danger" numberOfLines={2}>{error}</Txt> : null}
    </View>
  );
}

export const POLL_MS = 4000;

type Load = { k: 'loading' } | { k: 'none' } | { k: 'error' } | { k: 'run'; batch: Batch };

export default function BatchScreen() {
  const { c } = useTheme();
  const qc = useQueryClient();
  const insets = useSafeAreaInsets();
  const [load, setLoad] = useState<Load>({ k: 'loading' });
  const [run, setRun] = useState<RunState | null>(null);
  const runRef = useRef<RunState | null>(null);
  const [refill, setRefill] = useState(0);
  const [cl, setCl] = useState<{ job: string; busy: boolean; error: string | null } | null>(null);

  const report = useCallback((id: string, rs: Report[]) => {
    for (const r of rs) void batchApi.item(id, r.job_id, r.state, r.reason);
  }, []);

  const dispatch = useCallback(
    (e: RunEvent) => {
      const s = runRef.current;
      if (!s) return;
      const r = step(s, e);
      runRef.current = r.state;
      setRun(r.state);
      report(s.batchId, r.reports);
      // Gönderimi sunucu observed ile işaretler: partiyi yeniden çek.
      if (e.t === 'submitted' || (r.state.phase === 'done' && s.phase !== 'done')) void qc.invalidateQueries({ queryKey: ['batch'] });
    },
    [qc, report],
  );

  useEffect(() => {
    let alive = true;
    batchApi.current().then((r) => {
      if (!alive) return;
      if (!r.ok) return setLoad(r.status === 404 ? { k: 'none' } : { k: 'error' });
      if (!r.data) return setLoad({ k: 'none' });
      const st = start(r.data);
      runRef.current = st.state;
      setRun(st.state);
      report(r.data.id, st.reports);
      setLoad({ k: 'run', batch: r.data });
    });
    return () => {
      alive = false;
    };
  }, [report]);

  // CV paketi hazırlanırken partiyi yokla.
  const phase = run?.phase;
  const jobId = run ? run.items[run.idx]?.job_id : undefined;
  useEffect(() => {
    if (phase !== 'preparing' || !jobId) return;
    let alive = true;
    const tick = async () => {
      const r = await batchApi.current();
      if (!alive || !r.ok || !r.data) return;
      setLoad({ k: 'run', batch: r.data });
      const it = r.data.items.find((x) => x.job_id === jobId);
      if (it) dispatch({ t: 'packet', job_id: jobId, status: it.packet_status, state: it.state });
    };
    const id = setInterval(() => void tick(), POLL_MS);
    return () => {
      alive = false;
      clearInterval(id);
    };
  }, [phase, jobId, dispatch]);

  const onEvent = useCallback(
    (e: BatchBrowserEvent) => {
      if (e.t === 'complete') dispatch({ t: 'complete', ok: e.ok, blockers: e.blockers, submitting: e.submitting });
      else if (e.t === 'submit_result') dispatch({ t: 'submit_result', ok: e.ok, reason: e.reason });
      else dispatch({ t: 'submitted' });
    },
    [dispatch],
  );

  const stop = async () => {
    const s = runRef.current;
    if (!s) return;
    dispatch({ t: 'stop' });
    await batchApi.cancel(s.batchId);
    void qc.invalidateQueries({ queryKey: ['batch'] });
  };
  const writeCl = async () => {
    const s = runRef.current;
    const job = s?.items[s.idx]?.job_id;
    if (!job) return;
    setCl({ job, busy: true, error: null });
    const err = await writeCoverLetter(job);
    setCl({ job, busy: false, error: err });
    // Form yeniden doldurulur; motor yeni fill_result.complete yollar (tamamsa ve otomatikse gönderim sürer).
    if (!err && runRef.current?.items[runRef.current.idx]?.job_id === job) setRefill((n) => n + 1);
  };
  const home = () => (router.canGoBack() ? router.back() : router.replace('/'));

  if (load.k === 'loading') return <Loading />;
  if (load.k !== 'run' || !run) {
    return (
      <View style={styles.center}>
        <RouterStack.Screen options={{ title: 'Toplu başvuru' }} />
        <Empty icon="layers-outline" title={load.k === 'error' ? 'Parti alınamadı' : 'Açık parti yok'} action={<Button title="Bugün'e dön" onPress={home} />} />
      </View>
    );
  }

  if (run.phase === 'done' || run.phase === 'stopped') {
    return (
      <View style={styles.center} testID="batch-summary">
        <RouterStack.Screen options={{ title: 'Toplu başvuru' }} />
        <Txt variant="h1" style={{ textAlign: 'center' }}>{summaryText(run.items)}</Txt>
        {run.phase === 'stopped' ? <Txt muted style={{ textAlign: 'center' }}>Durduruldu</Txt> : null}
        <Button kind="primary" title="Bugün'e dön" onPress={home} />
      </View>
    );
  }

  const it = run.items[run.idx];
  const batch: BatchMode = { onEvent, refill };
  const clHere = cl && cl.job === it.job_id ? cl : null;
  const top = (
    <View style={[styles.top, { borderColor: c.border, backgroundColor: c.bg }]} testID="batch-top">
      <Row>
        <Txt weight="600" tabular>{counter(run)}</Txt>
        <Txt numberOfLines={1} style={{ flex: 1 }}>{it.company || it.title || ''}</Txt>
        <Button small kind="danger" title="Durdur" onPress={() => void stop()} />
      </Row>
      {load.batch.message ? <Txt variant="small" muted numberOfLines={2}>{load.batch.message}</Txt> : null}
      {run.phase === 'needs_user' ? (
        <NeedsUserLine text={needsLine(run)} cover={needsCoverLetter(run)} busy={clHere?.busy} error={clHere?.error} onWrite={() => void writeCl()} />
      ) : run.phase === 'submitting' ? (
        <Txt variant="small" muted>Gönderiliyor</Txt>
      ) : null}
    </View>
  );
  const bottom = (
    <Row style={[styles.bottom, { borderColor: c.border, backgroundColor: c.bg, paddingBottom: space.sm + insets.bottom }]}>
      <Button title="Atla" kind="ghost" onPress={() => dispatch({ t: 'skip' })} style={{ flex: 1 }} />
      <Button title="Sonraki" kind="primary" onPress={() => dispatch({ t: 'next' })} style={{ flex: 1 }} />
    </Row>
  );

  if (run.phase === 'preparing') {
    return (
      <View style={{ flex: 1, backgroundColor: c.bg }}>
        <RouterStack.Screen options={{ title: 'Toplu başvuru', gestureEnabled: false }} />
        {top}
        <View style={styles.center}>
          <Row style={{ justifyContent: 'center' }}>
            <ActivityIndicator size="small" color={c.primary} />
            <Txt muted>CV hazırlanıyor</Txt>
          </Row>
          {it.title ? <Txt style={{ textAlign: 'center' }}>{it.title}</Txt> : null}
        </View>
        {bottom}
      </View>
    );
  }

  return (
    <View style={{ flex: 1, backgroundColor: c.bg }}>
      {top}
      <View style={{ flex: 1 }}>
        <BrowserScreen key={it.job_id} jobId={it.job_id} batch={batch} />
      </View>
      {run.phase === 'needs_user' || run.phase === 'filling' ? bottom : null}
    </View>
  );
}

const styles = StyleSheet.create({
  center: { flex: 1, justifyContent: 'center', gap: space.md, padding: space.xl },
  top: { paddingHorizontal: space.md, paddingVertical: space.sm, gap: space.xs, borderBottomWidth: StyleSheet.hairlineWidth },
  bottom: { paddingHorizontal: space.md, paddingTop: space.sm, borderTopWidth: StyleSheet.hairlineWidth },
});
