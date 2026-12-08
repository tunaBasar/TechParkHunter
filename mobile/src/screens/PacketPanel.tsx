import { useEffect, useState } from 'react';
import { View } from 'react-native';
import { useRouter } from 'expo-router';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '@/api';
import { ApiError } from '@/api/client';
import type { Answer, Packet } from '@/api/schemas';
import { openCv, shareCv } from '@/lib/cvCache';
import { errMsg, fmtDateTime } from '@/lib/format';
import { useAction } from '@/lib/hooks';
import { space, useTheme } from '@/theme';
import { Button, Card, ConfirmSheet, Field, Notice, Pill, Row, Stack, Txt, success, type Tone } from '@/ui';
import { useToast } from '@/ui/Toast';

const STATUS: Record<string, [string, Tone]> = {
  generating: ['Hazırlanıyor…', 'maybe'],
  ready: ['Hazır', 'apply'],
  failed: ['Hata', 'danger'],
  applied: ['Başvuruldu', 'info'],
};

/** Açılır/kapanır liste ("çıkarılanlar", "yeniden yazılanlar"). */
function Disclosure({ title, children }: { title: string; children: React.ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <View>
      <Button small kind="ghost" icon={open ? 'chevron-down' : 'chevron-forward'} title={title} onPress={() => setOpen(!open)} style={{ alignSelf: 'flex-start', paddingHorizontal: 0 }} />
      {open ? <Stack gap={space.sm}>{children}</Stack> : null}
    </View>
  );
}

export const packetKey = (jobId: string) => ['packet', jobId] as const;

/** İlan detayındaki başvuru paketi: üret, durum yokla, CV, cover letter, cevaplar, doldur. */
export default function PacketPanel({ jobId, company, title }: { jobId: string; company: string; title: string }) {
  const router = useRouter();
  const toast = useToast();
  const qc = useQueryClient();
  const { c } = useTheme();
  const settings = useQuery({ queryKey: ['settings'], queryFn: api.settings.get });
  const q = useQuery({
    queryKey: packetKey(jobId),
    queryFn: async () => {
      try {
        return await api.packets.forJob(jobId);
      } catch (e) {
        if (e instanceof ApiError && e.status === 404) return null; // paket yok
        throw e;
      }
    },
    // Arka planda üretim sürerken 2,5 sn'de bir yokla.
    refetchInterval: (query) => (query.state.data?.status === 'generating' ? 2500 : false),
  });
  const p = q.data ?? null;

  const [cover, setCover] = useState('');
  const [answers, setAnswers] = useState<Answer[]>([]);
  const [dupAsk, setDupAsk] = useState(false);
  const [askApplied, setAskApplied] = useState(false);
  const [prevStatus, setPrevStatus] = useState<string | null>(null);

  // Sunucudaki paket değişince düzenleme alanlarını doldur.
  useEffect(() => {
    if (!p) return;
    setCover(p.cover_letter);
    setAnswers(p.answers);
  }, [p?.id, p?.cover_letter, p?.status, p?.answers]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (prevStatus === 'generating' && p?.status === 'ready') {
      success();
      toast('Paket hazır.');
      qc.invalidateQueries({ queryKey: ['job', jobId] });
    }
    setPrevStatus(p?.status ?? null);
  }, [p?.status]); // eslint-disable-line react-hooks/exhaustive-deps

  const setPacket = (pk: Packet) => qc.setQueryData(packetKey(jobId), pk);

  const create = useAction((force: boolean) => api.packets.create(jobId, force), {
    onSuccess: setPacket,
    onError: (e) => {
      toast(e instanceof ApiError && e.status === 409 && /sağlayıcı/i.test(e.message) ? 'CV/cover letter görevi için sağlayıcı atanmamış.' : errMsg(e), 'err');
      return true;
    },
  });
  const save = useAction(() => api.packets.patch(p!.id, { cover_letter: cover, answers }), {
    onSuccess: (pk) => {
      setPacket(pk);
      toast(pk.edit_warnings.length ? 'Kaydedildi, uyarıları kontrol et.' : 'Kaydedildi.', pk.edit_warnings.length ? 'err' : 'ok');
    },
  });
  const fill = useAction((confirm: boolean) => api.packets.fill(p!.id, confirm), {
    onSuccess: (r) => router.push({ pathname: '/canli/[id]', params: { id: r.session_id } }),
    onError: (e) => {
      if (e instanceof ApiError && e.status === 409 && /daha önce başvurulmuş/.test(e.message)) {
        setDupAsk(true);
        return true;
      }
    },
  });
  const applied = useAction(() => api.packets.applied(p!.id), {
    ok: 'Başvuru kaydedildi.',
    invalidate: [['job', jobId], ['jobs'], ['applications']],
    onSuccess: (pk) => {
      setPacket(pk);
      setAskApplied(false);
    },
  });
  const [cvBusy, setCvBusy] = useState<'' | 'open' | 'share'>('');
  async function cv(kind: 'open' | 'share') {
    if (!p) return;
    setCvBusy(kind);
    const name = `CV - ${company || 'ilan'} - ${title}`.slice(0, 80);
    try {
      if (kind === 'open') {
        const r = await openCv(p.id, name, settings.data?.phone_cv_cache);
        if (r.cached) toast('CV telefondaki önbellekten açıldı.');
      } else await shareCv(p.id, name, settings.data?.phone_cv_cache);
    } catch (e) {
      toast(errMsg(e), 'err');
    } finally {
      setCvBusy('');
    }
  }

  const dirty = !!p && (cover !== p.cover_letter || JSON.stringify(answers) !== JSON.stringify(p.answers));
  const editable = p?.status === 'ready';
  const st = p ? STATUS[p.status] ?? [p.status, 'skip'] : null;

  return (
    <Card>
      <Row>
        <Txt variant="title" style={{ flex: 1 }} accessibilityRole="header">
          Başvuru paketi
        </Txt>
        {st ? <Pill label={st[0]} tone={st[1]} /> : null}
      </Row>

      {q.isLoading ? <Txt muted>Yükleniyor…</Txt> : null}
      {q.isError ? <Notice kind="err" action={<Button small title="Tekrar dene" onPress={() => q.refetch()} />}>{errMsg(q.error)}</Notice> : null}

      {q.isSuccess && !p ? (
        <Stack>
          <Txt variant="small" muted>
            İlana özel CV (tek sayfa PDF), cover letter ve form cevapları Hayat Belgenden hazırlanır. Belgede olmayan hiçbir iddia eklenmez.
          </Txt>
          <Button title="Paket hazırla" kind="primary" icon="documents-outline" busy={create.isPending} onPress={() => create.mutate(false)} />
        </Stack>
      ) : null}

      {p?.status === 'generating' ? (
        <Notice kind="info" icon="hourglass-outline">
          CV, cover letter ve cevaplar yazılıp doğrulanıyor. Bu birkaç dakika sürebilir; ekrandan çıkabilirsin.
        </Notice>
      ) : null}

      {p?.status === 'failed' ? (
        <Stack>
          <Notice kind="warn">{p.error || 'Paket üretilemedi.'}</Notice>
          <Button title="Tekrar dene" icon="refresh" busy={create.isPending} onPress={() => create.mutate(true)} />
        </Stack>
      ) : null}

      {p && (p.status === 'ready' || p.status === 'applied') ? (
        <Stack>
          {p.warnings.map((w) => (
            <Notice key={w} kind="warn">
              {w}
            </Notice>
          ))}
          <Row style={{ flexWrap: 'wrap' }}>
            <Button small title="CV'yi aç" icon="document-text-outline" busy={cvBusy === 'open'} disabled={!p.cv_url} onPress={() => cv('open')} />
            <Button small title="Paylaş / kaydet" icon="share-outline" busy={cvBusy === 'share'} disabled={!p.cv_url} onPress={() => cv('share')} />
            <Txt variant="tiny" muted>
              Dil: {p.lang === 'tr' ? 'Türkçe' : 'İngilizce'}
            </Txt>
          </Row>

          {p.removed.length > 0 ? (
            <Disclosure title={`Doğrulayıcının çıkardığı ${p.removed.length} cümle`}>
              {p.removed.map((r, i) => (
                <View key={i} style={{ borderLeftWidth: 3, borderLeftColor: c.danger, paddingLeft: space.sm }}>
                  <Txt variant="small" style={{ textDecorationLine: 'line-through' }}>
                    {r.text}
                  </Txt>
                  <Txt variant="tiny" muted>
                    {[r.section, ...r.reasons].filter(Boolean).join(' · ')}
                  </Txt>
                </View>
              ))}
            </Disclosure>
          ) : null}
          {p.rewrites.length > 0 ? (
            <Disclosure title={`Doğrulayıcının yeniden yazdığı ${p.rewrites.length} cümle`}>
              {p.rewrites.map((r, i) => (
                <View key={i} style={{ borderLeftWidth: 3, borderLeftColor: c.maybe, paddingLeft: space.sm, gap: 2 }}>
                  <Txt variant="small" muted style={{ textDecorationLine: 'line-through' }}>
                    {r.from}
                  </Txt>
                  <Txt variant="small">{r.to}</Txt>
                  {r.reasons.length ? (
                    <Txt variant="tiny" muted>
                      {r.reasons.join('; ')}
                    </Txt>
                  ) : null}
                </View>
              ))}
            </Disclosure>
          ) : null}

          <Field label="Cover letter" multiline value={cover} onChangeText={setCover} editable={editable} style={{ minHeight: 220 }} />
          {answers.length ? (
            <Txt variant="small" weight="700">
              Form cevapları
            </Txt>
          ) : null}
          {answers.map((a, i) => (
            <Field
              key={`${a.key}-${i}`}
              label={`${a.question || a.key}${a.source === 'profile' ? ' (Arama Profilinden)' : ''}`}
              multiline
              style={{ minHeight: 72 }}
              value={a.answer}
              editable={editable}
              onChangeText={(v) => setAnswers((l) => l.map((x, j) => (j === i ? { ...x, answer: v, source: 'user' } : x)))}
            />
          ))}
          {p.edit_warnings.length > 0 ? (
            <Notice kind="warn">
              <Txt variant="small" weight="700" color="maybe">
                Düzenlemende Hayat Belgesinde bulunmayan ifadeler var:
              </Txt>
              {p.edit_warnings.map((w) => (
                <Txt key={w} variant="small" color="maybe">
                  • {w}
                </Txt>
              ))}
            </Notice>
          ) : null}

          {editable ? (
            <Stack gap={space.sm}>
              <Button title={dirty ? 'Düzenlemeleri kaydet' : 'Kaydedildi'} icon="save-outline" disabled={!dirty} busy={save.isPending} onPress={() => save.mutate(undefined)} />
              <Button title="Formu doldur" kind="primary" icon="desktop-outline" busy={fill.isPending} onPress={() => fill.mutate(false)} />
              <Txt variant="tiny" muted>
                Form sunucudaki tarayıcıda doldurulur ve son adımda durur. “Başvur”a canlı görünümde sen basarsın.
              </Txt>
              <Button title="Başvurdum (elle kaydet)" kind="ghost" icon="checkmark-done-outline" onPress={() => setAskApplied(true)} />
            </Stack>
          ) : null}
          {p.status === 'applied' ? <Notice kind="ok">{`Başvuruldu: ${fmtDateTime(p.applied_at)}`}</Notice> : null}
        </Stack>
      ) : null}

      <ConfirmSheet
        visible={dupAsk}
        title="Bu şirkete daha önce başvurdun"
        text={`${p?.company || company} şirketine daha önce başvuru kaydı var. Yine de formu doldurayım mı?`}
        confirmLabel="Evet, doldur"
        busy={fill.isPending}
        onClose={() => setDupAsk(false)}
        onConfirm={() => {
          setDupAsk(false);
          fill.mutate(true);
        }}
      />
      <ConfirmSheet
        visible={askApplied}
        title="Başvuru kaydedilsin mi?"
        text="Bu ilana başvurduğunu kaydedeyim mi? Başvurularım listesine eklenir."
        confirmLabel="Evet, başvurdum"
        busy={applied.isPending}
        onClose={() => setAskApplied(false)}
        onConfirm={() => applied.mutate(undefined)}
      />
    </Card>
  );
}
