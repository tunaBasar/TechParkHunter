import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api } from '@/api';
import { ApiError } from '@/api/client';
import type { SavedAnswer } from '@/api/schemas';
import { useAction, useRefresh } from '@/lib/hooks';
import { Button, Card, ConfirmSheet, Empty, ErrorBox, Field, Loading, Notice, Row, Screen, Stack, Txt } from '@/ui';

function Item({ a }: { a: SavedAnswer }) {
  const [edit, setEdit] = useState(false);
  const [val, setVal] = useState(a.value);
  const [ask, setAsk] = useState(false);
  const save = useAction(() => api.fill.updateAnswer(a.id, val.trim()), { ok: 'Cevap güncellendi.', invalidate: [['saved-answers']], onSuccess: () => setEdit(false) });
  const del = useAction(() => api.fill.removeAnswer(a.id), { ok: 'Cevap silindi.', invalidate: [['saved-answers']], onSuccess: () => setAsk(false) });
  return (
    <Card>
      <Txt variant="small" weight="700">{a.question}</Txt>
      {edit ? (
        <Stack>
          <Field label="Cevap" multiline value={val} onChangeText={setVal} autoFocus />
          <Row>
            <Button small kind="primary" icon="save-outline" title="Kaydet" disabled={!val.trim() || val.trim() === a.value} busy={save.isPending} onPress={() => save.mutate(undefined)} />
            <Button small kind="ghost" title="Vazgeç" onPress={() => { setVal(a.value); setEdit(false); }} />
          </Row>
        </Stack>
      ) : (
        <>
          <Txt variant="small" selectable>{a.value}</Txt>
          <Row>
            <Button small icon="create-outline" title="Düzenle" onPress={() => setEdit(true)} accessibilityLabel={`${a.question} cevabını düzenle`} />
            <Button small kind="danger" icon="trash-outline" title="Sil" onPress={() => setAsk(true)} accessibilityLabel={`${a.question} cevabını sil`} />
          </Row>
        </>
      )}
      <ConfirmSheet visible={ask} danger title="Cevap silinsin mi?" text="Sonraki formlarda bu soru için cevap otomatik girilmez." confirmLabel="Sil" busy={del.isPending} onClose={() => setAsk(false)} onConfirm={() => del.mutate(undefined)} />
    </Card>
  );
}

/** Kayıtlı cevaplar: form doldururken senin düzelttiğin ya da yazdığın cevaplar. */
export default function SavedAnswers() {
  const q = useQuery({ queryKey: ['saved-answers'], queryFn: api.fill.savedAnswers, retry: false });
  const refresh = useRefresh(q.refetch);
  const missing = q.error instanceof ApiError && q.error.status === 404;
  return (
    <Screen refresh={refresh}>
      <Notice>Başvuru formlarında yazdığın cevaplar burada saklanır ve benzer sorularda yeniden kullanılır. Şifre ve TC kimlik numarası kaydedilmez.</Notice>
      {q.isLoading ? (
        <Loading rows={3} />
      ) : missing ? (
        <Empty icon="cloud-offline-outline" title="Sunucu bu özelliği henüz desteklemiyor">Sunucu güncellenince burada görünür.</Empty>
      ) : q.isError ? (
        <ErrorBox error={q.error} onRetry={() => q.refetch()} />
      ) : !q.data?.length ? (
        <Empty icon="chatbox-ellipses-outline" title="Kayıtlı cevap yok">Formda bir soruyu kendin doldurup gönderdiğinde burada görünür.</Empty>
      ) : (
        q.data.map((a) => <Item key={a.id} a={a} />)
      )}
    </Screen>
  );
}
