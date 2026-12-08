import { useState } from 'react';
import { View } from 'react-native';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '@/api';
import { ApiError } from '@/api/client';
import type { Provider, Rec, Recommendations, Routing, RoutingTask } from '@/api/schemas';
import { fmtDate } from '@/lib/format';
import { PROVIDER_TYPES, TASKS } from '@/lib/providers';
import { useAction, useRefresh } from '@/lib/hooks';
import { space } from '@/theme';
import { Button, Card, Chip, ConfirmSheet, ErrorBox, Field, IconButton, ListRow, Loading, Notice, Pill, Row, Screen, SectionTitle, Sheet, Stack, Txt, type Tone } from '@/ui';
import { useToast } from '@/ui/Toast';
import ProviderForm from './ProviderForm';

const ST: Record<string, [string, Tone]> = { ok: ['Çalışıyor', 'apply'], untested: ['Denenmedi', 'maybe'], error: ['Hata', 'danger'] };
export const THINK: Record<string, string> = { off: 'kapalı', low: 'düşük', medium: 'orta', high: 'yüksek' };

/** Sağlayıcı türü + moduna uyan öneri bloğu. */
export function recFor(recs: Recommendations | undefined, p: Pick<Provider, 'type' | 'mode'> | undefined) {
  if (!recs || !p) return undefined;
  return recs.providers.find((r) => r.type === p.type && r.mode === p.mode) ?? recs.providers.find((r) => r.type === p.type);
}
const recText = (r: Rec) => `Önerimiz: ${r.model}${r.thinking ? `, düşünme ${THINK[r.thinking] ?? r.thinking}` : ''}.${r.reason ? ` ${r.reason}` : ''}`;

export default function Providers() {
  const toast = useToast();
  const qc = useQueryClient();
  const prov = useQuery({ queryKey: ['providers'], queryFn: api.ai.providers });
  const routing = useQuery({ queryKey: ['routing'], queryFn: api.ai.routing });
  const recs = useQuery({ queryKey: ['recommendations'], queryFn: api.ai.recommendations, retry: false, staleTime: 3_600_000 });
  const refresh = useRefresh(() => Promise.all([prov.refetch(), routing.refetch(), recs.refetch()]));
  const [del, setDel] = useState<Provider | null>(null);
  const [pick, setPick] = useState<RoutingTask | null>(null);
  const [pickProv, setPickProv] = useState('');
  const [pickModel, setPickModel] = useState('');
  const [pickThink, setPickThink] = useState<string | null>(null);
  const [presetFor, setPresetFor] = useState<Provider | null>(null);
  const list = prov.data ?? [];
  const r = routing.data;
  const levels = recs.data?.thinking_levels ?? ['off', 'low', 'medium', 'high'];

  const test = useAction((p: Provider) => api.ai.testProvider(p.id), {
    invalidate: [['providers']],
    onSuccess: (res) => toast(res.ok ? 'Bağlantı başarılı.' : res.error || 'Bağlantı başarısız.', res.ok ? 'ok' : 'err'),
  });
  const remove = useAction((p: Provider) => api.ai.removeProvider(p.id), { ok: 'Sağlayıcı silindi.', invalidate: [['providers'], ['routing']], onSuccess: () => setDel(null) });
  const assign = useAction((next: Routing) => api.ai.setRouting(next), {
    ok: 'Atama kaydedildi.',
    onSuccess: (res) => qc.setQueryData(['routing'], res),
    onError: () => {
      void routing.refetch();
    },
  });
  const preset = useAction((p: Provider) => api.ai.preset(p.id), {
    ok: 'Öneriler uygulandı.',
    onSuccess: (res) => {
      qc.setQueryData(['routing'], res);
      setPresetFor(null);
    },
  });

  const provOf = (id: string | null | undefined) => list.find((p) => p.id === id);
  const setTask = (k: RoutingTask, id: string | null, model: string | null, thinking: string | null) => {
    if (!r) return;
    assign.mutate({ ...r, [k]: id, models: { ...(r.models ?? {}), [k]: id ? model : null }, thinking: { ...(r.thinking ?? {}), [k]: id ? thinking : null } });
  };
  function openTask(k: RoutingTask) {
    if (!list.length) return toast('Önce bir sağlayıcı ekle.', 'err');
    setPickProv(r?.[k] ?? '');
    setPickModel(r?.models?.[k] ?? '');
    setPickThink(r?.thinking?.[k] ?? null);
    setPick(k);
  }
  function saveTask() {
    if (!pick) return;
    setTask(pick, pickProv || null, pickModel.trim() || null, pickThink);
    setPick(null);
  }
  const recsMissing = recs.isError;

  return (
    <Screen refresh={refresh}>
      {prov.isLoading ? (
        <Loading rows={2} />
      ) : prov.isError ? (
        <ErrorBox error={prov.error} onRetry={() => prov.refetch()} />
      ) : list.length === 0 ? (
        <Notice kind="warn">Henüz sağlayıcı yok. Aşağıdan ekle, yoksa ilanlar değerlendirilemez.</Notice>
      ) : (
        list.map((p) => {
          const [l, tone] = ST[p.status] ?? [p.status || 'Bilinmiyor', 'skip'];
          const rb = recFor(recs.data, p);
          return (
            <Card key={p.id}>
              <Row style={{ alignItems: 'flex-start' }}>
                <View style={{ flex: 1 }}>
                  <Txt variant="title">{p.label}</Txt>
                  <Txt variant="tiny" muted>
                    {[PROVIDER_TYPES[p.type]?.label ?? p.type, p.mode === 'cli' ? 'CLI / abonelik' : 'API anahtarı', p.model, p.has_secret ? 'anahtar kayıtlı' : ''].filter(Boolean).join(' · ')}
                  </Txt>
                </View>
                <Pill label={l} tone={tone} />
              </Row>
              {p.last_error ? <Notice kind="err">{p.last_error}</Notice> : null}
              {rb?.note ? <Txt variant="small" muted>{rb.note}</Txt> : null}
              <Button small kind="ghost" icon="sparkles-outline" title="Tüm önerileri uygula" onPress={() => setPresetFor(p)} style={{ alignSelf: 'flex-start' }} />
              <Row>
                <Button small style={{ flex: 1 }} title="Bağlantıyı dene" icon="flash-outline" busy={test.isPending && test.variables?.id === p.id} onPress={() => test.mutate(p)} />
                <IconButton icon="trash-outline" color="danger" label={`${p.label} sağlayıcısını sil`} onPress={() => setDel(p)} />
              </Row>
            </Card>
          );
        })
      )}

      <SectionTitle>Görev bazında atama</SectionTitle>
      {recsMissing ? (
        <Notice kind="info">{recs.error instanceof ApiError && recs.error.status === 404 ? 'Model önerileri henüz sunucuda yok; atamaları elle yapabilirsin.' : 'Öneriler yüklenemedi; atamaları elle yapabilirsin.'}</Notice>
      ) : recs.data?.checked_at ? (
        <Txt variant="tiny" muted>{`Öneriler tavsiyedir, istediğin modeli seçebilirsin. Son kontrol: ${fmtDate(recs.data.checked_at)}`}</Txt>
      ) : null}
      {routing.isError ? <ErrorBox error={routing.error} onRetry={() => routing.refetch()} /> : null}
      {r ? (
        <Card style={{ paddingVertical: 0 }}>
          {TASKS.map(([key, label, hint]) => {
            const k = key as RoutingTask;
            const p = provOf(r[k]);
            const model = r.models?.[k] ?? null;
            const think = r.thinking?.[k] ?? null;
            const rec = recFor(recs.data, p)?.tasks[k];
            const differs = !!rec && (rec.model !== (model ?? '') || (rec.thinking ?? null) !== think);
            const now = p ? [p.label, model, think ? `düşünme ${THINK[think] ?? think}` : null].filter(Boolean).join(' · ') : 'Atanmadı';
            return (
              <View key={k}>
                <ListRow title={label} subtitle={`${hint}\n${now}`} chevron onPress={() => openTask(k)} />
                {rec ? (
                  <Stack gap={4} style={{ paddingBottom: space.sm }}>
                    <Txt variant="tiny" muted>{recText(rec)}</Txt>
                    {differs ? <Button small kind="ghost" title="Öneriyi uygula" onPress={() => setTask(k, p!.id, rec.model || null, rec.thinking)} style={{ alignSelf: 'flex-start', paddingHorizontal: 0 }} /> : null}
                  </Stack>
                ) : null}
              </View>
            );
          })}
        </Card>
      ) : null}

      <SectionTitle>Yeni sağlayıcı</SectionTitle>
      <Card>
        <ProviderForm
          onAdded={() => {
            toast('Sağlayıcı eklendi.');
            void qc.invalidateQueries({ queryKey: ['providers'] });
          }}
        />
      </Card>

      <Sheet visible={!!pick} title={TASKS.find((t) => t[0] === pick)?.[1] ?? ''} onClose={() => setPick(null)}>
        <Txt variant="small" weight="700">Sağlayıcı</Txt>
        <Row style={{ flexWrap: 'wrap' }}>
          {[{ id: '', label: 'Atanmadı' }, ...list].map((p) => (
            <Chip key={p.id || 'none'} label={p.label} selected={pickProv === p.id} onPress={() => setPickProv(p.id)} />
          ))}
        </Row>
        {pickProv ? (
          <>
            <Field label="Model (isteğe bağlı)" hint="Boş bırakırsan sağlayıcının varsayılan modeli kullanılır." value={pickModel} onChangeText={setPickModel} autoCapitalize="none" autoCorrect={false} placeholder="ör. opus, sonnet" />
            <Txt variant="small" weight="700">Düşünme seviyesi</Txt>
            <Row style={{ flexWrap: 'wrap' }}>
              <Chip label="Varsayılan" selected={pickThink == null} onPress={() => setPickThink(null)} />
              {levels.map((l) => (
                <Chip key={l} label={THINK[l] ?? l} selected={pickThink === l} onPress={() => setPickThink(l)} />
              ))}
            </Row>
            {pick && recFor(recs.data, provOf(pickProv))?.tasks[pick] ? (
              <Notice>{recText(recFor(recs.data, provOf(pickProv))!.tasks[pick])}</Notice>
            ) : null}
          </>
        ) : null}
        <Button title="Kaydet" kind="primary" icon="save-outline" busy={assign.isPending} onPress={saveTask} />
      </Sheet>
      <ConfirmSheet
        visible={!!presetFor}
        title="Tüm öneriler uygulansın mı?"
        text={`“${presetFor?.label ?? ''}” tüm görevlere önerilen model ve düşünme seviyesiyle atanır. Mevcut atamalar değişir; sonra istediğin görevi elle değiştirebilirsin.`}
        confirmLabel="Uygula"
        busy={preset.isPending}
        onClose={() => setPresetFor(null)}
        onConfirm={() => presetFor && preset.mutate(presetFor)}
      />
      <ConfirmSheet visible={!!del} danger title="Sağlayıcı silinsin mi?" text={`“${del?.label ?? ''}” silinir, atandığı görevler boşta kalır.`} confirmLabel="Sil" busy={remove.isPending} onClose={() => setDel(null)} onConfirm={() => del && remove.mutate(del)} />
    </Screen>
  );
}
