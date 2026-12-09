import { useEffect, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api } from '@/api';
import { fmtDateTime } from '@/lib/format';
import { useAction } from '@/lib/hooks';
import { Button, ErrorBox, Field, Loading, Screen, Txt } from '@/ui';
import { SearchPlanCard } from '@/features/searchplan/SearchPlanCard';

export default function ProfilePrompt() {
  const q = useQuery({ queryKey: ['profile'], queryFn: api.profile.get });
  const [text, setText] = useState('');
  useEffect(() => {
    if (q.data) setText(q.data.text);
  }, [q.data]);
  const save = useAction(() => api.profile.put(text), { ok: 'Arama Profili kaydedildi.', invalidate: [['profile'], ['search-plan']] });
  const dirty = !!q.data && text !== q.data.text;

  if (q.isLoading) return <Screen><Loading rows={2} /></Screen>;
  if (q.isError || !q.data) return <Screen><ErrorBox error={q.error} onRetry={() => q.refetch()} /></Screen>;
  return (
    <Screen footer={<Button style={{ flex: 1 }} title={dirty ? 'Kaydet' : 'Kaydedildi'} kind="primary" icon="save-outline" disabled={!dirty} busy={save.isPending} onPress={() => save.mutate(undefined)} />}>
      <SearchPlanCard />
      <Txt variant="small" muted>
        Her yapay zeka işine eklenen kalıcı yönerge. Şehir, maaş, başlangıç durumu, hariç şirketler, yazım tarzı gibi tercihlerini düz yazıyla yaz. Kodda bu tercihlerden hiçbiri gömülü değildir.
      </Txt>
      <Field
        label="Arama Profili metni"
        multiline
        value={text}
        onChangeText={setText}
        style={{ minHeight: 360 }}
        placeholder="Örn: Ankara ve uzaktan. Junior pozisyonlar. Savunma sanayi hariç."
        hint={`${text.length} karakter${q.data.updated_at ? `, son kayıt ${fmtDateTime(q.data.updated_at)}` : ''}`}
      />
    </Screen>
  );
}
