import { useState } from 'react';
import { Linking } from 'react-native';
import { useQuery } from '@tanstack/react-query';
import { api } from '@/api';
import type { KnowledgeDoc } from '@/api/schemas';
import { errMsg, fmtDate, fmtSize } from '@/lib/format';
import { useAction, useRefresh } from '@/lib/hooks';
import { DOC_TYPES, pickFile } from '@/lib/pick';
import { space } from '@/theme';
import { Button, Card, ConfirmSheet, Empty, ErrorBox, IconButton, ListRow, Loading, Notice, Row, Screen, SectionTitle, Stack, Txt } from '@/ui';
import { useToast } from '@/ui/Toast';

const OK_EXT = /\.(md|markdown|txt|pdf)$/i;

export default function LifeDoc() {
  const toast = useToast();
  const docs = useQuery({ queryKey: ['docs'], queryFn: api.knowledge.docs });
  const sug = useQuery({ queryKey: ['suggestions'], queryFn: api.knowledge.suggestions });
  const st = useQuery({
    queryKey: ['enrich'],
    queryFn: api.knowledge.enrichStatus,
    refetchInterval: (q) => (q.state.data?.running ? 3000 : false),
  });
  const refresh = useRefresh(() => Promise.all([docs.refetch(), sug.refetch(), st.refetch()]));
  const [del, setDel] = useState<KnowledgeDoc | null>(null);
  const [uploading, setUploading] = useState(false);

  async function upload() {
    try {
      const f = await pickFile(DOC_TYPES);
      if (!f) return;
      if (!OK_EXT.test(f.name)) return toast('Yalnızca .md, .txt ya da .pdf yükleyebilirsin.', 'err');
      setUploading(true);
      await api.knowledge.upload(f);
      toast('Dosya yüklendi.');
      await docs.refetch();
    } catch (e) {
      toast(errMsg(e), 'err');
    } finally {
      setUploading(false);
    }
  }
  const remove = useAction((d: KnowledgeDoc) => api.knowledge.remove(d.id), { ok: 'Silindi.', invalidate: [['docs']], onSuccess: () => setDel(null) });
  const enrich = useAction(() => api.knowledge.enrich(), { ok: 'Linkler taranıyor, öneriler birazdan burada olacak.', invalidate: [['enrich'], ['suggestions']] });
  const decide = useAction(({ id, ok }: { id: string | number; ok: boolean }) => api.knowledge.decide(id, ok), {
    invalidate: [['suggestions'], ['docs']],
    onSuccess: (_, a) => toast(a.ok ? 'Belgene eklendi.' : 'Reddedildi.'),
  });

  const pending = (sug.data ?? []).filter((s) => s.status === 'pending');
  const s = st.data;
  const last = s?.last;
  const stText = s?.running ? 'Taranıyor' : last?.error ? `Hata: ${last.error}` : last ? `${last.read ?? 0} link okundu, ${last.suggestions ?? 0} öneri` : 'Henüz taranmadı';

  return (
    <Screen refresh={refresh}>
      <Txt variant="small" muted>
        Yaptığın her şeyin anlatıldığı belgeler. Markdown, metin ya da PDF. CV, ön yazı ve cevaplar yalnızca buradaki bilgilerle yazılır.
      </Txt>
      <Button title="Dosya yükle" icon="cloud-upload-outline" kind="primary" busy={uploading} onPress={upload} />
      {docs.isLoading ? (
        <Loading rows={2} />
      ) : docs.isError ? (
        <ErrorBox error={docs.error} onRetry={() => docs.refetch()} />
      ) : !docs.data?.length ? (
        <Empty icon="document-text-outline" title="Henüz belge yok">
          Hayat Belgeni yükle, tüm CV ve yazılar bundan beslenir.
        </Empty>
      ) : (
        <Card style={{ paddingVertical: 0 }}>
          {docs.data.map((d) => (
            <ListRow
              key={String(d.id)}
              icon="document-outline"
              title={d.filename}
              subtitle={`${fmtSize(d.size)}, ${fmtDate(d.created_at)}`}
              right={<IconButton icon="trash-outline" color="danger" label={`${d.filename} dosyasını sil`} onPress={() => setDel(d)} />}
            />
          ))}
        </Card>
      )}

      <SectionTitle right={<Button small title="Linkleri tara" icon="search-outline" busy={enrich.isPending || !!s?.running} onPress={() => enrich.mutate(undefined)} />}>
        Zenginleştirme önerileri
      </SectionTitle>
      <Txt variant="small" muted>
        Belgendeki GitHub, portfolyo ve Medium linkleri okunup öneri çıkarılır. Her ekleme senin onayınla girer.
      </Txt>
      {s ? (
        <Stack gap={4}>
          <Txt variant="small" muted accessibilityRole="text">{`Durum: ${stText}`}</Txt>
          {(last?.errors ?? []).slice(0, 3).map((e) => (
            <Txt key={e.url} variant="tiny" muted>{`${e.url}: ${e.error}`}</Txt>
          ))}
        </Stack>
      ) : null}
      {sug.isLoading ? (
        <Loading rows={2} />
      ) : sug.isError ? (
        <ErrorBox error={sug.error} onRetry={() => sug.refetch()} />
      ) : pending.length === 0 ? (
        <Txt variant="small" muted>Bekleyen öneri yok.</Txt>
      ) : (
        pending.map((p) => (
          <Card key={String(p.id)}>
            <Txt>{p.text}</Txt>
            {p.evidence ? <Notice>{`Kanıt: ${p.evidence}`}</Notice> : null}
            {p.source_url ? (
              <Txt variant="tiny" color="primary" numberOfLines={1}>
                <Txt variant="tiny" color="primary" style={{ textDecorationLine: 'underline' }}>{p.source_url}</Txt>
              </Txt>
            ) : null}
            <Row style={{ marginTop: space.sm }}>
              <Button style={{ flex: 1 }} title="Kabul" kind="primary" icon="checkmark" onPress={() => decide.mutate({ id: p.id, ok: true })} />
              <Button style={{ flex: 1 }} title="Ret" icon="close" onPress={() => decide.mutate({ id: p.id, ok: false })} />
              {p.source_url ? <IconButton icon="open-outline" label="Kaynağı aç" onPress={() => Linking.openURL(p.source_url)} /> : null}
            </Row>
          </Card>
        ))
      )}
      <ConfirmSheet visible={!!del} danger title="Belge silinsin mi?" text={`“${del?.filename ?? ''}” silinecek.`} confirmLabel="Sil" busy={remove.isPending} onClose={() => setDel(null)} onConfirm={() => del && remove.mutate(del)} />
    </Screen>
  );
}
