/**
 * Arama planı: telefonun LinkedIn ve Indeed'de ne arayacağı. Kısa hal, düzenleme ve "Claude'a yeniden hazırlat".
 * Eski sunucuda uç yoksa (404) hiçbir şey gösterilmez.
 */
import { useState } from 'react';
import { Pressable, View } from 'react-native';
import { useRouter } from 'expo-router';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '@/api';
import { ApiError } from '@/api/client';
import type { PlaceMode, PlanLevel, SearchPlan, SearchPlanInput } from '@/api/schemas';
import { errMsg } from '@/lib/format';
import { useAction } from '@/lib/hooks';
import { space } from '@/theme';
import { Button, Card, Chip, Field, IconButton, Row, Sheet, Txt } from '@/ui';
import { useToast } from '@/ui/Toast';
import { DAY_OPTIONS, LEVEL_LABEL, MODE_LABEL, NEED_PROVIDER_TEXT, NO_PLAN_TEXT, STALE_TEXT, hasPlan, parseKeywords, planSummary, toInput, validateInput } from './plan';

/** null: plan yok; undefined: uç yok (eski sunucu). */
export function useSearchPlan() {
  return useQuery({
    queryKey: ['search-plan'],
    queryFn: async (): Promise<SearchPlan | null | undefined> => {
      try {
        const p = await api.searchPlan.get();
        return hasPlan(p) ? p : null;
      } catch (e) {
        if (e instanceof ApiError && e.status === 404) return undefined;
        throw e;
      }
    },
    staleTime: 60_000,
    retry: false,
  });
}

/** Önerme eylemi: 409'da "Önce Claude'u bağla" ve Sağlayıcılar'a geçiş. */
export function useSuggestPlan() {
  const router = useRouter();
  const toast = useToast();
  return useAction(() => api.searchPlan.suggest(), {
    ok: 'Arama planı hazırlandı.',
    invalidate: [['search-plan']],
    onError: (e) => {
      if (e instanceof ApiError && e.status === 409) {
        // Sağlayıcı yok ya da Arama Profili boş: sunucunun mesajı yol gösterir.
        const noProvider = /sağlayıcı/i.test(e.message);
        toast(noProvider ? NEED_PROVIDER_TEXT : e.message, 'err');
        if (noProvider) router.push('/saglayicilar');
        return true;
      }
      if (e instanceof ApiError && e.status === 404) {
        toast('Sunucu arama planını henüz desteklemiyor.', 'err');
        return true;
      }
      return false;
    },
  });
}

/** Bugün ekranı: plan hiç yoksa tek satır. */
export function NoPlanLine() {
  const plan = useSearchPlan();
  const suggest = useSuggestPlan();
  if (plan.data !== null) return null;
  return (
    <Pressable accessibilityRole="button" disabled={suggest.isPending} onPress={() => suggest.mutate(undefined)} style={{ marginTop: space.sm }}>
      <Txt variant="small" color="primary" weight="600">
        {suggest.isPending ? 'Arama planı hazırlanıyor' : NO_PLAN_TEXT}
      </Txt>
    </Pressable>
  );
}

/** Arama Profili ekranının üstündeki kart. */
export function SearchPlanCard() {
  const plan = useSearchPlan();
  const suggest = useSuggestPlan();
  const [edit, setEdit] = useState(false);
  if (plan.data === undefined) return null;
  const p = plan.data;
  return (
    <Card>
      <Row>
        <Txt variant="title" style={{ flex: 1 }} accessibilityRole="header">Arama planı</Txt>
        {p ? <IconButton icon="create-outline" label="Arama planını düzenle" onPress={() => setEdit(true)} /> : null}
      </Row>
      <Txt variant="small" muted={!p}>{p ? planSummary(p) : "Telefon LinkedIn ve Indeed'de bu plana göre arar. Henüz plan yok."}</Txt>
      {p?.stale ? <Txt variant="small" color="maybe">{STALE_TEXT}</Txt> : null}
      <Row style={{ flexWrap: 'wrap' }}>
        <Button small kind={p && !p.stale ? 'secondary' : 'primary'} icon="sparkles-outline" title={p ? "Claude'a yeniden hazırlat" : "Claude'a hazırlat"} busy={suggest.isPending} onPress={() => suggest.mutate(undefined)} />
        {!p ? <Button small icon="create-outline" title="Kendim yazayım" onPress={() => setEdit(true)} /> : null}
      </Row>
      {edit ? <PlanEditor initial={toInput(p)} onClose={() => setEdit(false)} /> : null}
    </Card>
  );
}

const LEVELS: PlanLevel[] = ['intern', 'entry', 'junior'];
const MODES: PlaceMode[] = ['office', 'remote', 'any'];

function PlanEditor({ initial, onClose }: { initial: SearchPlanInput; onClose: () => void }) {
  const qc = useQueryClient();
  const [kw, setKw] = useState(initial.keywords.join(', '));
  const [places, setPlaces] = useState(initial.places.length ? initial.places : [{ name: '', mode: 'office' as PlaceMode }]);
  const [levels, setLevels] = useState<PlanLevel[]>(initial.levels);
  const [days, setDays] = useState<number | null>(initial.posted_within_days);
  const [err, setErr] = useState('');
  const body: SearchPlanInput = { keywords: parseKeywords(kw), places: places.map((x) => ({ name: x.name.trim(), mode: x.mode })).filter((x) => x.name || x.mode === 'remote'), levels, posted_within_days: days };
  const save = useAction((b: SearchPlanInput) => api.searchPlan.put(b), {
    ok: 'Arama planı kaydedildi.',
    onSuccess: (r) => {
      qc.setQueryData(['search-plan'], r);
      onClose();
    },
    onError: (e) => {
      setErr(errMsg(e));
      return true;
    },
  });
  const submit = () => {
    const v = validateInput(body);
    if (v) return setErr(v);
    setErr('');
    save.mutate(body);
  };
  const setPlace = (i: number, patch: Partial<{ name: string; mode: PlaceMode }>) => setPlaces((l) => l.map((x, j) => (j === i ? { ...x, ...patch } : x)));

  return (
    <Sheet visible title="Arama planı" onClose={onClose}>
      <Field label="Anahtar kelimeler" value={kw} onChangeText={setKw} placeholder="backend developer, java, go" hint="Virgülle ayır. En çok 8." autoCapitalize="none" />
      <Txt variant="small" weight="600">Yerler</Txt>
      {places.map((pl, i) => (
        <View key={i} style={{ gap: space.xs }}>
          <Row>
            <View style={{ flex: 1 }}>
              <Field label={`Yer ${i + 1}`} value={pl.name} onChangeText={(t) => setPlace(i, { name: t })} placeholder={pl.mode === 'remote' ? 'Türkiye ya da boş' : 'İzmir'} />
            </View>
            <IconButton icon="trash-outline" label={`Yer ${i + 1} sil`} onPress={() => setPlaces((l) => l.filter((_, j) => j !== i))} />
          </Row>
          <Row style={{ flexWrap: 'wrap' }}>
            {MODES.map((m) => (
              <Chip key={m} label={MODE_LABEL[m]} selected={pl.mode === m} onPress={() => setPlace(i, { mode: m })} />
            ))}
          </Row>
        </View>
      ))}
      {places.length < 6 ? <Button small icon="add" title="Yer ekle" onPress={() => setPlaces((l) => [...l, { name: '', mode: 'office' }])} /> : null}
      <Txt variant="small" weight="600">Seviyeler</Txt>
      <Row style={{ flexWrap: 'wrap' }}>
        {LEVELS.map((l) => (
          <Chip key={l} label={LEVEL_LABEL[l]} selected={levels.includes(l)} onPress={() => setLevels((x) => (x.includes(l) ? x.filter((y) => y !== l) : [...x, l]))} />
        ))}
      </Row>
      <Txt variant="small" weight="600">Kaç günlük ilanlar</Txt>
      <Row style={{ flexWrap: 'wrap' }}>
        {DAY_OPTIONS.map((d) => (
          <Chip key={d} label={d === 1 ? 'Son gün' : `Son ${d} gün`} selected={days === d} onPress={() => setDays(d)} />
        ))}
      </Row>
      {err ? <Txt variant="small" color="danger">{err}</Txt> : null}
      <Button kind="primary" icon="save-outline" title="Kaydet" busy={save.isPending} onPress={submit} />
    </Sheet>
  );
}
