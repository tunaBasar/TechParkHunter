/**
 * Bugün kartı: "{AI} 6 ilana başvurmanı öneriyor", işaretlenebilir satırlar ve "6 ilana başvur".
 * Açık parti varsa kart yerine ilerleme "2/6 · GitLab · Dolduruluyor" ve "Devam". Uç yoksa (404) hiçbir şey.
 */
import { useMemo, useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import { useRouter } from 'expo-router';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Ionicons } from '@expo/vector-icons';
import { Button, Notice, Row, Score, Txt } from '@/ui';
import { space, useTheme } from '@/theme';
import { useAiName } from '@/lib/ai';
import { batchApi, type SuggestedItem } from './api';
import { cardLine, progressLine } from './machine';

export const BATCH_ROUTE = '/toplu';

/** Uç yoksa ya da hata varsa null: kart gizlenir. */
export async function fetchSuggested(): Promise<SuggestedItem[] | null> {
  const r = await batchApi.suggested();
  return r.ok ? r.data.items : null;
}

export async function fetchCurrent() {
  const r = await batchApi.current();
  return r.ok ? r.data : null;
}

export function startError(status: number): string {
  if (status === 409) return 'Açık bir parti var';
  if (status === 404) return 'Sunucu toplu başvuruyu desteklemiyor';
  return 'Parti başlatılamadı';
}

export function BatchProgressView({ text, message, onContinue }: { text: string; message?: string | null; onContinue: () => void }) {
  const { c } = useTheme();
  return (
    <View style={[styles.box, { borderColor: c.border }]} testID="batch-progress">
      <Row>
        <Txt weight="600" numberOfLines={1} style={{ flex: 1 }}>
          {text}
        </Txt>
        <Button small kind="primary" title="Devam" onPress={onContinue} />
      </Row>
      {message ? <Txt variant="small" muted>{message}</Txt> : null}
    </View>
  );
}

export function BatchSuggestView({
  ai,
  items,
  busy,
  error,
  onStart,
}: {
  ai: string;
  items: SuggestedItem[];
  busy?: boolean;
  error?: string;
  onStart: (ids: string[]) => void;
}) {
  const { c } = useTheme();
  const [off, setOff] = useState<ReadonlySet<string>>(new Set());
  const chosen = items.filter((x) => !off.has(x.job_id)).map((x) => x.job_id);
  const toggle = (id: string) =>
    setOff((s) => {
      const n = new Set(s);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });
  return (
    <View style={[styles.box, { borderColor: c.border }]} testID="batch-suggest">
      <Txt variant="title">{`${ai} ${items.length} ilana başvurmanı öneriyor`}</Txt>
      <Txt variant="small" muted>{cardLine(chosen.length)}</Txt>
      <View>
        {items.map((it) => {
          const on = !off.has(it.job_id);
          return (
            <Pressable
              key={it.job_id}
              accessibilityRole="checkbox"
              accessibilityState={{ checked: on }}
              accessibilityLabel={[it.title, it.company].filter(Boolean).join(', ') || 'İlan'}
              onPress={() => toggle(it.job_id)}
              style={styles.row}
            >
              <Ionicons name={on ? 'checkbox' : 'square-outline'} size={20} color={on ? c.primary : c.faint} />
              <View style={{ flex: 1, minWidth: 0 }}>
                <Txt numberOfLines={1} color={on ? 'text' : 'faint'}>{it.title || 'Başlık yok'}</Txt>
                <Txt variant="small" muted numberOfLines={1}>
                  {[it.company, it.reason].filter(Boolean).join(' · ')}
                </Txt>
              </View>
              {it.score != null ? <Score score={it.score} /> : null}
            </Pressable>
          );
        })}
      </View>
      {error ? <Notice kind="err">{error}</Notice> : null}
      <Button
        kind="primary"
        title={`${chosen.length} ilana başvur`}
        disabled={!chosen.length}
        busy={busy}
        onPress={() => onStart(chosen)}
      />
    </View>
  );
}

export default function BatchCard() {
  const router = useRouter();
  const qc = useQueryClient();
  const ai = useAiName();
  const current = useQuery({ queryKey: ['batch', 'current'], queryFn: fetchCurrent, retry: false, staleTime: 15_000 });
  const progress = useMemo(() => progressLine(current.data, ai), [current.data, ai]);
  const suggested = useQuery({ queryKey: ['batch', 'suggested'], queryFn: fetchSuggested, retry: false, staleTime: 60_000, enabled: !progress && !current.isLoading });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const go = () => router.push(BATCH_ROUTE as never);

  if (progress) return <BatchProgressView text={progress} message={current.data?.message} onContinue={go} />;
  const items = suggested.data ?? [];
  if (!items.length) return null;
  const startBatch = async (ids: string[]) => {
    setBusy(true);
    setError('');
    const r = await batchApi.create(ids);
    setBusy(false);
    if (!r.ok) {
      setError(startError(r.status));
      if (r.status === 409) void current.refetch();
      return;
    }
    qc.setQueryData(['batch', 'current'], r.data);
    void qc.invalidateQueries({ queryKey: ['batch', 'suggested'] });
    go();
  };
  // Öneri listesi değişince seçim baştan kurulsun.
  return <BatchSuggestView key={items.map((x) => x.job_id).join(',')} ai={ai} items={items} busy={busy} error={error} onStart={(ids) => void startBatch(ids)} />;
}

const styles = StyleSheet.create({
  box: { gap: space.sm, padding: space.lg, borderRadius: 12, borderWidth: StyleSheet.hairlineWidth },
  row: { flexDirection: 'row', alignItems: 'center', gap: space.md, paddingVertical: space.sm },
});
