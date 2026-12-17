import { useState } from 'react';
import { View } from 'react-native';
import { api } from '@/api';
import type { HumanizeResult, QueueItem } from '@/api/schemas';
import { errMsg } from '@/lib/format';
import { useAction } from '@/lib/hooks';
import { useWide } from '@/lib/layout';
import { space } from '@/theme';
import { Button, Field, Notice, Row, Stack, Txt } from '@/ui';

export type HumanizeEntry = { item: Pick<QueueItem, 'id' | 'company'>; res?: HumanizeResult; error?: string };

/** Seçilenleri sırayla (aynı anda 1) humanize eder. Hiçbir şey yazmaz. */
export async function runHumanizeBatch(
  items: Pick<QueueItem, 'id' | 'company'>[],
  call: (id: number) => Promise<HumanizeResult> = (id) => api.queue.humanize(id),
  onProgress?: (done: number, total: number) => void,
): Promise<HumanizeEntry[]> {
  const out: HumanizeEntry[] = [];
  onProgress?.(0, items.length);
  for (const item of items) {
    try {
      out.push({ item, res: await call(item.id) });
    } catch (e) {
      out.push({ item, error: errMsg(e) });
    }
    onProgress?.(out.length, items.length);
  }
  return out;
}

function Col({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <View style={{ flex: 1, minWidth: 0, gap: space.xs }}>
      <Txt variant="small" weight="600">{title}</Txt>
      {children}
    </View>
  );
}

/** Tek taslak için eski ve yeni metin yan yana. Kabul edilmeden hiçbir şey yazılmaz. */
export function HumanizeCompare({ entry, text, onText, onAccept, onCancel, busy }: { entry: HumanizeEntry & { res: HumanizeResult }; text: string; onText: (t: string) => void; onAccept: () => void; onCancel: () => void; busy?: boolean }) {
  const wide = useWide();
  const { res } = entry;
  return (
    <Stack gap={space.sm}>
      <Txt variant="title">{entry.item.company || 'Taslak'}</Txt>
      <View style={{ flexDirection: wide ? 'row' : 'column', gap: space.md }}>
        <Col title="Eski metin">
          <Txt variant="small" muted selectable>{res.original}</Txt>
        </Col>
        <Col title="Yeni metin">
          <Field label="Yeni metin" multiline style={{ minHeight: 180 }} value={text} onChangeText={onText} />
        </Col>
      </View>
      {res.fixes.length ? (
        <Stack gap={2}>
          <Txt variant="small" weight="600">Düzeltmeler</Txt>
          {res.fixes.map((x, i) => <Txt key={i} variant="tiny" muted>{`· ${x}`}</Txt>)}
        </Stack>
      ) : null}
      {res.dropped.length ? (
        <Stack gap={2}>
          <Txt variant="small" weight="600">Denetimin çıkardığı cümleler</Txt>
          {res.dropped.map((d, i) => <Txt key={i} variant="tiny" muted>{`· ${d.metin}${d.neden.length ? ` (${d.neden.join(', ')})` : ''}`}</Txt>)}
        </Stack>
      ) : null}
      {res.warnings.map((w, i) => <Notice key={i} kind="warn">{w}</Notice>)}
      <Row>
        <Button small kind="primary" title="Kabul et" icon="checkmark" busy={busy} onPress={onAccept} />
        <Button small title="Vazgeç" onPress={onCancel} />
      </Row>
    </Stack>
  );
}

/** Tek ve toplu sonuçlar için ortak karşılaştırma ekranı. */
export function HumanizeReview({ entries, onClose }: { entries: HumanizeEntry[]; onClose: () => void }) {
  const [texts, setTexts] = useState<Record<number, string>>(() => Object.fromEntries(entries.filter((e) => e.res).map((e) => [e.item.id, e.res!.body])));
  const [gone, setGone] = useState<Set<number>>(new Set());
  const [failed, setFailed] = useState<Record<number, string>>({});
  const [busyId, setBusyId] = useState<number | null>(null);
  const drop = (id: number) => setGone((s) => new Set(s).add(id));
  const accept = useAction(
    async (e: HumanizeEntry) => {
      setBusyId(e.item.id);
      try {
        await api.queue.humanizeAccept(e.item.id, { body: texts[e.item.id] ?? e.res!.body, original: e.res!.original });
        drop(e.item.id);
      } catch (x) {
        setFailed((f) => ({ ...f, [e.item.id]: errMsg(x) }));
      } finally {
        setBusyId(null);
      }
    },
    { invalidate: [['queue']] },
  );
  const ok = entries.filter((e) => e.res && !gone.has(e.item.id));
  const errs = entries.filter((e) => e.error);
  const acceptAll = useAction(
    async () => {
      for (const e of ok) await accept.mutateAsync(e);
    },
    { ok: 'Seçilenler kabul edildi.' },
  );
  const left = ok.filter((e) => !gone.has(e.item.id));
  return (
    <Stack gap={space.lg}>
      {errs.map((e) => <Notice key={e.item.id} kind="err">{`${e.item.company}: ${e.error}`}</Notice>)}
      {Object.entries(failed).map(([id, m]) => <Notice key={id} kind="err">{m}</Notice>)}
      {left.map((e) => (
        <HumanizeCompare
          key={e.item.id}
          entry={e as HumanizeEntry & { res: HumanizeResult }}
          text={texts[e.item.id] ?? ''}
          onText={(t) => setTexts((s) => ({ ...s, [e.item.id]: t }))}
          busy={busyId === e.item.id}
          onAccept={() => accept.mutate(e)}
          onCancel={() => drop(e.item.id)}
        />
      ))}
      {left.length > 1 ? <Button kind="primary" title={`Tümünü kabul et (${left.length})`} busy={acceptAll.isPending} onPress={() => acceptAll.mutate(undefined)} /> : null}
      {left.length === 0 ? <Button title="Kapat" onPress={onClose} /> : null}
    </Stack>
  );
}
