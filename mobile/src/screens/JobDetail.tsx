import { useLayoutEffect, useState } from 'react';
import { Linking, Platform, View } from 'react-native';
import { useNavigation, useRouter } from 'expo-router';
import { useQuery } from '@tanstack/react-query';
import { api } from '@/api';
import { ApiError } from '@/api/client';
import { atsOf, evalOf, fmtDate } from '@/lib/format';
import { useAction, useRefresh } from '@/lib/hooks';
import { space, useTheme } from '@/theme';
import { Button, Card, ConfirmSheet, DecisionPill, ErrorBox, Loading, Notice, Pill, Row, ScoreBadge, Screen, Stack, Txt } from '@/ui';
import PacketPanel from './PacketPanel';

function ScoreBar({ score }: { score: number }) {
  const { c } = useTheme();
  return (
    <View accessible accessibilityLabel={`Puan ${score} / 100`} style={{ flex: 1, height: 8, borderRadius: 4, backgroundColor: c.surface2, overflow: 'hidden' }}>
      <View style={{ width: `${Math.max(0, Math.min(100, score))}%`, height: '100%', backgroundColor: c.primary }} />
    </View>
  );
}

const Bullets = ({ items }: { items: string[] }) => (
  <Stack gap={4}>
    {items.map((r, i) => (
      <Txt key={i} variant="small">
        • {r}
      </Txt>
    ))}
  </Stack>
);

/** `embedded`: masaüstünde Akış'ın sağ panelinde; başlığı değiştirmez, geçince `onSkipped` çağrılır. */
export default function JobDetail({ id, embedded, onSkipped }: { id: string; embedded?: boolean; onSkipped?: () => void }) {
  const router = useRouter();
  const navigation = useNavigation();
  const [noProv, setNoProv] = useState(false);
  const [askSkip, setAskSkip] = useState(false);
  const [askHr, setAskHr] = useState(false);
  const q = useQuery({ queryKey: ['job', id], queryFn: () => api.jobs.get(id) });
  const refresh = useRefresh(q.refetch);
  const j = q.data;

  useLayoutEffect(() => {
    if (j && !embedded) navigation.setOptions({ title: j.company || 'İlan' });
  }, [navigation, j, embedded]);

  const noProvider = (e: unknown) => {
    if (e instanceof ApiError && e.status === 409) {
      setNoProv(true);
      return true;
    }
  };
  const evaluate = useAction(() => api.jobs.evaluate(id), { ok: 'Değerlendirme tamamlandı.', invalidate: [['job', id], ['jobs']], onError: noProvider });
  const skip = useAction(() => api.jobs.patch(id, { status: 'skipped' }), {
    ok: 'İlan geçildi.',
    invalidate: [['jobs']],
    onSuccess: () => (embedded ? onSkipped?.() : router.back()),
  });
  const hr = useAction(() => api.jobs.outreach(id, { force: true, ensure_packet: true }), {
    ok: (r) => {
      const n = r.created?.length ?? 0;
      return n ? `${n} taslak onay kuyruğuna eklendi.` : r.skipped[0] ? `Taslak oluşmadı: ${r.skipped[0]}` : 'İK kişisi bulunamadı.';
    },
    invalidate: [['queue']],
    onSuccess: () => setAskHr(false),
    onError: (e) => {
      setAskHr(false);
      return noProvider(e);
    },
  });

  if (q.isLoading) return <Screen><Loading rows={4} /></Screen>;
  if (q.isError || !j) return <Screen><ErrorBox error={q.error} onRetry={() => q.refetch()} /></Screen>;

  const e = evalOf(j);
  const ats = atsOf(j);
  const link = j.apply_url || j.url;
  const emailChannel = j.apply_type === 'email' || /^mailto:/i.test(j.apply_url);
  const apply = () => {
    if (Platform.OS === 'android') router.push({ pathname: '/tarayici', params: { job_id: j.id } } as never);
    else if (link) void Linking.openURL(link);
  };

  return (
    <Screen
      refresh={refresh}
      footer={
        <>
          {emailChannel ? null : (
            <Button
              small
              kind="primary"
              style={{ flex: 1 }}
              title="Başvur"
              icon={Platform.OS === 'android' ? 'create-outline' : 'open-outline'}
              disabled={!link}
              onPress={apply}
              accessibilityLabel={Platform.OS === 'android' ? 'Başvur, ilanı uygulama içi tarayıcıda aç ve formu doldur' : 'Başvur, ilanı yeni sekmede aç'}
            />
          )}
          <Button small kind={emailChannel ? 'primary' : 'secondary'} style={{ flex: 1 }} title="İK taslağı" icon="mail-outline" onPress={() => setAskHr(true)} />
          <Button small title="Geç" kind="danger" icon="close-circle-outline" onPress={() => setAskSkip(true)} accessibilityLabel="İlanı geç" />
        </>
      }
    >
      <Stack gap={4}>
        <Txt variant="h2">{j.title}</Txt>
        <Txt muted>{[j.company, j.location, j.source, j.salary].filter(Boolean).join(' · ')}</Txt>
        {j.posted_at || j.collected_at ? (
          <Txt variant="tiny" muted>
            {j.posted_at ? `Yayın: ${fmtDate(j.posted_at)}` : `Toplandı: ${fmtDate(j.collected_at)}`}
          </Txt>
        ) : null}
      </Stack>

      <Card>
        <Row>
          <Txt variant="title" style={{ flex: 1 }} accessibilityRole="header">
            Yapay zeka değerlendirmesi
          </Txt>
          <DecisionPill decision={e.decision} />
        </Row>
        {e.decision ? (
          <Stack>
            {e.score != null ? (
              <Row gap={space.md}>
                <ScoreBadge score={e.score} />
                <ScoreBar score={e.score} />
              </Row>
            ) : null}
            {e.reason ? <Txt>{e.reason}</Txt> : null}
            {e.reasons.length ? (
              <>
                <Txt variant="small" weight="700">Nedenler</Txt>
                <Bullets items={e.reasons} />
              </>
            ) : null}
            {e.risks.length ? (
              <>
                <Txt variant="small" weight="700">Riskler</Txt>
                <Bullets items={e.risks} />
              </>
            ) : null}
            <Button small kind="ghost" icon="sparkles-outline" title="Yeniden değerlendir" busy={evaluate.isPending} onPress={() => evaluate.mutate(undefined)} style={{ alignSelf: 'flex-start' }} />
          </Stack>
        ) : (
          <Stack>
            <Txt variant="small" muted>
              Bu ilan henüz değerlendirilmedi.
            </Txt>
            <Button title="Şimdi değerlendir" icon="sparkles-outline" kind="primary" busy={evaluate.isPending} onPress={() => evaluate.mutate(undefined)} />
          </Stack>
        )}
        {noProv ? (
          <Notice kind="warn" action={<Button small title="Sağlayıcılar" onPress={() => router.push('/saglayicilar')} />}>
            Bu iş için yapay zeka sağlayıcısı atanmamış.
          </Notice>
        ) : null}
      </Card>

      <Card>
        <Row>
          <Txt variant="title" style={{ flex: 1 }} accessibilityRole="header">
            ATS sinyali
          </Txt>
          {ats.score != null ? <ScoreBadge score={ats.score} label="ATS puanı" /> : null}
        </Row>
        <Txt variant="tiny" muted>
          Kural tabanlı eşleşme, yalnızca bir sinyaldir. Karar yapay zeka ve senin elinde.
        </Txt>
        {ats.signals.length ? <Notice kind="warn" icon="shield-outline">{`Dikkat (bilgi amaçlı): ${ats.signals.join(', ')}`}</Notice> : null}
        {ats.flags.length ? <Notice kind="warn">{ats.flags.join(', ')}</Notice> : null}
        {ats.matched.length ? (
          <Row style={{ flexWrap: 'wrap' }}>
            <Txt variant="small">Eşleşen:</Txt>
            {ats.matched.map((m) => (
              <Pill key={m} label={m} tone="apply" />
            ))}
          </Row>
        ) : null}
        {ats.missing.length ? (
          <Row style={{ flexWrap: 'wrap' }}>
            <Txt variant="small">Eksik:</Txt>
            {ats.missing.map((m) => (
              <Pill key={m} label={m} tone="skip" />
            ))}
          </Row>
        ) : null}
      </Card>

      <PacketPanel jobId={j.id} company={j.company} title={j.title} />

      <Card>
        <Txt variant="title" accessibilityRole="header">
          İlan açıklaması
        </Txt>
        <Txt variant="small" selectable>
          {j.description || 'Açıklama yok.'}
        </Txt>
        {link && !/^mailto:/i.test(link) && Platform.OS === 'android' ? (
          <Button small kind="ghost" icon="open-outline" title="İlanı tarayıcıda aç" style={{ alignSelf: 'flex-start' }} onPress={() => void Linking.openURL(link)} />
        ) : null}
      </Card>

      <ConfirmSheet visible={askSkip} title="İlan geçilsin mi?" text="Bu ilan akıştan kalkar (Geç filtresinde görünmeye devam eder)." confirmLabel="Geç" danger busy={skip.isPending} onClose={() => setAskSkip(false)} onConfirm={() => skip.mutate(undefined)} />
      <ConfirmSheet
        visible={askHr}
        title="İK taslağı hazırlansın mı?"
        text="Şirketin İK kişileri aranır, mail ve LinkedIn daveti taslakları Onay kuyruğuna düşer. Sen onaylamadan hiçbir şey gönderilmez."
        confirmLabel="Taslak hazırla"
        busy={hr.isPending}
        onClose={() => setAskHr(false)}
        onConfirm={() => hr.mutate(undefined)}
      />
    </Screen>
  );
}
