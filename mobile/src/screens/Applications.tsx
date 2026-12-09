import { memo, useCallback, useMemo, useState } from 'react';
import { Pressable, SectionList, StyleSheet, View } from 'react-native';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '@/api';
import { ApiError } from '@/api/client';
import type { Application } from '@/api/schemas';
import { openCv } from '@/lib/cvCache';
import { errMsg, fmtDate, fmtDateTime, meta, sourceName } from '@/lib/format';
import { useAction, useRefresh } from '@/lib/hooks';
import { groupByStage, stageOf, type Stage } from '@/lib/stage';
import { space, useTheme } from '@/theme';
import { READABLE } from '@/lib/layout';
import { Button, Empty, ErrorBox, Field, Loading, Row, STAGES, Sheet, StageMark, Txt, tap } from '@/ui';
import { useToast } from '@/ui/Toast';

/** Eski çağıranlar için: serbest metin durumdan aşama adı. */
export const statusOf = (s: string): [string, Stage] => {
  const st = stageOf({ status: s });
  return [STAGES.find((x) => x.key === st)!.label, st];
};

const AppRow = memo(function AppRow({ a, onOpen }: { a: Application; onOpen: (a: Application) => void }) {
  const { c } = useTheme();
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={`${a.company}, ${a.title || a.position}`}
      onPress={() => {
        tap();
        onOpen(a);
      }}
      style={({ pressed, hovered }: { pressed: boolean; hovered?: boolean }) => [styles.row, (pressed || hovered) && { backgroundColor: c.surface2 }]}
    >
      <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
        <Txt weight="600" numberOfLines={1}>
          {a.company || 'Şirket belirtilmemiş'}
        </Txt>
        <Txt variant="small" muted numberOfLines={1}>
          {a.title || a.position || 'Pozisyon belirtilmemiş'}
        </Txt>
        {a.stage_note ? (
          <Txt variant="small" numberOfLines={2}>
            {a.stage_note}
          </Txt>
        ) : null}
      </View>
      <View style={{ alignItems: 'flex-end', gap: 2 }}>
        <Txt variant="tiny" color="faint" tabular>
          {a.applied_at ? fmtDate(a.applied_at) : ''}
        </Txt>
        <Txt variant="tiny" color="faint" numberOfLines={1}>
          {sourceName(a.channel)}
        </Txt>
      </View>
    </Pressable>
  );
});

function StageSheet({ a, onClose }: { a: Application | null; onClose: () => void }) {
  const { c } = useTheme();
  const toast = useToast();
  const qc = useQueryClient();
  const settings = useQuery({ queryKey: ['settings'], queryFn: api.settings.get });
  const [note, setNote] = useState('');
  const [cvBusy, setCvBusy] = useState(false);
  const [unsupported, setUnsupported] = useState(false);
  const current = a ? stageOf(a) : 'applied';
  const save = useAction((stage: Stage) => api.setApplicationStage(a!.id, stage, note.trim() || undefined), {
    ok: 'Aşama güncellendi.',
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['applications'] });
      onClose();
    },
    onError: (e) => {
      if (e instanceof ApiError && (e.status === 404 || e.status === 405) && !/kayıt|bulunamad/i.test(e.message)) {
        setUnsupported(true);
        return true;
      }
    },
  });
  if (!a) return null;
  const cv = async () => {
    if (!a.packet_id) return;
    setCvBusy(true);
    try {
      const r = await openCv(a.packet_id, `CV - ${a.company} - ${a.position}`.slice(0, 80), settings.data?.phone_cv_cache);
      if (r.cached) toast('CV telefondaki kopyadan açıldı.');
    } catch (e) {
      toast(errMsg(e), 'err');
    } finally {
      setCvBusy(false);
    }
  };
  return (
    <Sheet visible title={a.company || 'Başvuru'} onClose={onClose}>
      <Txt muted>{meta(a.title || a.position, a.location, a.channel, a.applied_at && fmtDate(a.applied_at))}</Txt>
      {a.stage_changed_at ? <Txt variant="small" color="faint">{`Aşama son değişiklik: ${fmtDateTime(a.stage_changed_at)}`}</Txt> : null}
      <Txt variant="small" weight="600" muted>
        Aşama
      </Txt>
      <View style={{ borderTopWidth: StyleSheet.hairlineWidth, borderColor: c.border }}>
        {STAGES.map((s) => {
          const on = s.key === current;
          return (
            <Pressable
              key={s.key}
              accessibilityRole="radio"
              accessibilityState={{ selected: on, disabled: save.isPending }}
              accessibilityLabel={s.label}
              disabled={save.isPending || unsupported}
              onPress={() => {
                tap();
                if (!on || note.trim()) save.mutate(s.key);
              }}
              style={({ pressed }) => [styles.stageRow, { borderColor: c.border }, pressed && { backgroundColor: c.surface2 }]}
            >
              <StageMark stage={s.key} />
              <View style={{ flex: 1 }} />
              {on ? <Txt variant="small" muted>şu an</Txt> : null}
            </Pressable>
          );
        })}
      </View>
      <Field label="Not" placeholder="Mülakat salı 14:00" value={note} onChangeText={setNote} hint="Aşamayla birlikte kaydedilir." />
      {unsupported ? <Txt variant="small" color="danger">Sunucu aşama değiştirmeyi henüz desteklemiyor. Sunucu güncellenince tekrar dene.</Txt> : null}
      {a.notes ? <Txt variant="small" muted>{a.notes}</Txt> : null}
      {a.packet_id ? <Button small title="Gönderilen CV'yi aç" icon="document-text-outline" busy={cvBusy} onPress={cv} style={{ alignSelf: 'flex-start' }} /> : null}
    </Sheet>
  );
}

export default function Applications() {
  const { c } = useTheme();
  const q = useQuery({ queryKey: ['applications'], queryFn: api.applications });
  const refresh = useRefresh(q.refetch);
  const [open, setOpen] = useState<Application | null>(null);
  const onOpen = useCallback((a: Application) => setOpen(a), []);
  const sections = useMemo(() => groupByStage(q.data ?? []).map((g) => ({ ...g, data: g.items })), [q.data]);
  const active = sections.filter((s) => s.stage === 'replied' || s.stage === 'interview' || s.stage === 'offer').reduce((n, s) => n + s.data.length, 0);

  return (
    <>
      <SectionList
        sections={q.isLoading || q.isError ? [] : sections}
        keyExtractor={(a) => String(a.id)}
        renderItem={({ item }) => <AppRow a={item} onOpen={onOpen} />}
        renderSectionHeader={({ section }) => (
          <Row style={[styles.head, { backgroundColor: c.bg, borderColor: c.border }]}>
            <StageMark stage={section.stage} />
            <View style={{ flex: 1 }} />
            <Txt variant="small" color="faint" tabular>
              {section.data.length}
            </Txt>
          </Row>
        )}
        stickySectionHeadersEnabled
        contentContainerStyle={styles.list}
        refreshControl={refresh}
        ListHeaderComponent={
          q.data?.length ? (
            <View style={{ gap: 2, paddingHorizontal: space.xs, marginBottom: space.sm }}>
              <Txt variant="h1">{`${q.data.length} başvuru`}</Txt>
              <Txt variant="small" muted>
                {active ? `${active} tanesi ilerliyor. Aşamayı değiştirmek için başvuruya dokun.` : 'Aşamayı değiştirmek için başvuruya dokun.'}
              </Txt>
            </View>
          ) : undefined
        }
        ListEmptyComponent={
          q.isLoading ? (
            <Loading />
          ) : q.isError ? (
            <ErrorBox error={q.error} onRetry={() => q.refetch()} />
          ) : (
            <Empty icon="briefcase-outline" title="Henüz başvuru yok">
              Başvurduğun ya da içe aktardığın başvurular burada aşamalarına göre durur.
            </Empty>
          )
        }
      />
      <StageSheet key={open ? String(open.id) : 'none'} a={open} onClose={() => setOpen(null)} />
    </>
  );
}

const styles = StyleSheet.create({
  list: { paddingHorizontal: space.md, paddingTop: space.md, paddingBottom: space.xxl * 2, width: '100%', maxWidth: READABLE, alignSelf: 'center' },
  head: { paddingTop: space.lg, paddingBottom: space.sm, paddingHorizontal: space.xs, borderBottomWidth: StyleSheet.hairlineWidth },
  row: { flexDirection: 'row', alignItems: 'flex-start', gap: space.md, paddingVertical: space.md, paddingHorizontal: space.xs, borderRadius: 6 },
  stageRow: { flexDirection: 'row', alignItems: 'center', minHeight: 48, paddingHorizontal: space.xs, borderBottomWidth: StyleSheet.hairlineWidth },
});
