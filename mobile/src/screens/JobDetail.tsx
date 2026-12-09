import { useLayoutEffect, useState } from 'react';
import { Linking, Platform, View } from 'react-native';
import { useNavigation, useRouter } from 'expo-router';
import { useQuery } from '@tanstack/react-query';
import { api } from '@/api';
import { ApiError } from '@/api/client';
import { ago, atsOf, evalOf, meta, signed, sourceName, type FitItem } from '@/lib/format';
import { useAction, useRefresh } from '@/lib/hooks';
import { space, scoreBand, useTheme } from '@/theme';
import { Button, ConfirmSheet, ErrorBox, Loading, Notice, Row, Score, Screen, Section, Stack, Txt } from '@/ui';
import PacketPanel, { PacketLine, useCreatePacket, usePacket } from './PacketPanel';
import { useAiName } from '@/lib/ai';

const VERDICT = { apply: 'Uygun', maybe: 'Belki uygun', skip: 'Zayıf eşleşme' } as const;

function Lines({ items, mark, color }: { items: string[]; mark: string; color: 'apply' | 'maybe' | 'muted' }) {
  const { c } = useTheme();
  return (
    <Stack gap={6}>
      {items.map((r, i) => (
        <Row key={i} style={{ alignItems: 'flex-start' }}>
          <Txt variant="small" style={{ width: 14, color: c[color] }} weight="600">
            {mark}
          </Txt>
          <Txt variant="small" style={{ flex: 1 }}>
            {r}
          </Txt>
        </Row>
      ))}
    </Stack>
  );
}

/** Artı ya da eksi kalemler: sabit genişlikli rakam sütunu ve metin. */
export function FitLines({ items, tone }: { items: FitItem[]; tone: 'apply' | 'danger' }) {
  const { c } = useTheme();
  return (
    <Stack gap={6}>
      {items.map((x, i) => (
        <Row key={i} style={{ alignItems: 'flex-start' }} gap={space.md}>
          <Txt variant="small" tabular weight="600" style={{ width: 32, textAlign: 'right', color: c[tone], opacity: 0.85 }}>
            {signed(x.points)}
          </Txt>
          <Txt variant="small" style={{ flex: 1 }}>
            {x.text}
          </Txt>
        </Row>
      ))}
    </Stack>
  );
}

/** Puan dökümü: büyük puan, 50 referansı, artılar, eksiler, puana girmeyen tercihler. */
export function FitBreakdown({ score, base, items, notes, verdict }: { score: number | null; base: number; items: FitItem[]; notes: string[]; verdict?: string }) {
  const plus = items.filter((x) => x.points > 0).sort((a, b) => b.points - a.points);
  const minus = items.filter((x) => x.points < 0).sort((a, b) => a.points - b.points);
  return (
    <Stack gap={space.lg}>
      <Row gap={space.md} style={{ alignItems: 'center' }}>
        <Score score={score} size="lg" bare={!!verdict} />
        <View style={{ flex: 1, gap: 2 }}>
          {verdict ? <Txt variant="title" color={score != null ? scoreBand(score) : 'text'}>{verdict}</Txt> : null}
          <Txt variant="small" color="faint">{`${base}'den başlar`}</Txt>
        </View>
      </Row>
      {plus.length ? (
        <Stack gap={space.sm}>
          <Txt variant="small" weight="600" muted>Artılar</Txt>
          <FitLines items={plus} tone="apply" />
        </Stack>
      ) : null}
      {minus.length ? (
        <Stack gap={space.sm}>
          <Txt variant="small" weight="600" muted>Eksiler</Txt>
          <FitLines items={minus} tone="danger" />
        </Stack>
      ) : null}
      {notes.length ? (
        <Stack gap={space.sm}>
          <Txt variant="small" weight="600" muted>Tercihlerin</Txt>
          <Txt variant="tiny" color="faint">Puana girmez.</Txt>
          <Lines items={notes} mark="·" color="muted" />
        </Stack>
      ) : null}
    </Stack>
  );
}

/** `embedded`: masaüstünde Akış'ın sağ panelinde; başlığı değiştirmez, geçince `onSkipped` çağrılır. */
export default function JobDetail({ id, embedded, onSkipped }: { id: string; embedded?: boolean; onSkipped?: () => void }) {
  const router = useRouter();
  const navigation = useNavigation();
  const [noProv, setNoProv] = useState(false);
  const [askSkip, setAskSkip] = useState(false);
  const [askHr, setAskHr] = useState(false);
  const [more, setMore] = useState(false);
  const q = useQuery({ queryKey: ['job', id], queryFn: () => api.jobs.get(id) });
  const ai = useAiName();
  const packet = usePacket(id);
  const createPacket = useCreatePacket(id);
  const refresh = useRefresh(q.refetch);
  const j = q.data;

  useLayoutEffect(() => {
    if (j && !embedded) navigation.setOptions({ title: '' });
  }, [navigation, j, embedded]);

  const noProvider = (e: unknown) => {
    if (e instanceof ApiError && e.status === 409) {
      setNoProv(true);
      return true;
    }
  };
  const evaluate = useAction(() => api.jobs.evaluate(id, true), { ok: 'Puanlandı.', invalidate: [['job', id], ['jobs']], onError: noProvider });
  const skip = useAction(() => api.jobs.patch(id, { status: 'skipped' }), {
    ok: 'İlan geçildi.',
    invalidate: [['jobs']],
    onSuccess: () => (embedded ? onSkipped?.() : router.back()),
  });
  const hr = useAction(() => api.jobs.outreach(id, { force: true, ensure_packet: true }), {
    ok: (r) => {
      const n = r.created?.length ?? 0;
      return n ? `${n} taslak Onay kuyruğuna eklendi.` : r.skipped[0] ? `Taslak oluşmadı: ${r.skipped[0]}` : 'İK kişisi bulunamadı.';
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
    // Paket yoksa üretim başlar; tarayıcı hazır olunca CV'yi forma ekler.
    const pk = packet.data;
    if (packet.isSuccess && (!pk || pk.status === 'failed')) createPacket.mutate(!!pk);
    if (Platform.OS === 'android') router.push({ pathname: '/tarayici', params: { job_id: j.id } } as never);
    else if (link) void Linking.openURL(link);
  };
  const desc = j.description || '';
  const longDesc = desc.length > 900;

  return (
    <Screen
      refresh={refresh}
      footer={
        <View style={{ flex: 1, gap: space.sm }}>
          <PacketLine jobId={j.id} />
          <Row>
            {emailChannel ? (
              <Button small kind="primary" style={{ flex: 1 }} title="İK'ya yaz" icon="mail-outline" onPress={() => setAskHr(true)} />
            ) : (
              <Button
                small
                kind="primary"
                style={{ flex: 1 }}
                title="Başvur"
                disabled={!link}
                onPress={apply}
                accessibilityLabel={Platform.OS === 'android' ? 'Başvur, ilanı uygulama içinde aç ve formu doldur' : 'Başvur, ilanı yeni sekmede aç'}
              />
            )}
            {emailChannel ? null : <Button small kind="ghost" title="İK'ya yaz" onPress={() => setAskHr(true)} />}
            <Button small kind="ghost" title="Geç" onPress={() => setAskSkip(true)} accessibilityLabel="İlanı geç" />
          </Row>
        </View>
      }
    >
      <Stack gap={6}>
        <Txt variant="small" weight="500" muted>
          {j.company || 'Şirket belirtilmemiş'}
        </Txt>
        <Txt variant="h2" accessibilityRole="header" selectable>
          {j.title}
        </Txt>
        <Txt variant="small" muted>
          {meta(j.location, j.remote ? 'uzaktan' : '', j.salary, sourceName(j.source), ago(j.posted_at || j.collected_at))}
        </Txt>
      </Stack>

      <Section title={`${ai} ne diyor`}>
        {e.prefilter ? (
          <Txt muted>{e.reason ? `Elendi: ${e.reason}` : 'Elendi'}</Txt>
        ) : e.decision && e.breakdown.length ? (
          <FitBreakdown score={e.score} base={e.base} items={e.breakdown} notes={e.notes} verdict={VERDICT[e.decision]} />
        ) : e.decision ? (
          <>
            <Row style={{ alignItems: 'flex-start' }} gap={space.md}>
              <Score score={e.score} size="lg" bare />
              <View style={{ flex: 1, gap: 4 }}>
                <Txt variant="title" color={e.score != null ? scoreBand(e.score) : 'text'}>
                  {VERDICT[e.decision]}
                </Txt>
                {e.reason ? <Txt>{e.reason}</Txt> : null}
              </View>
            </Row>
            {e.reasons.length ? <Lines items={e.reasons} mark="+" color="apply" /> : null}
            {e.risks.length ? <Lines items={e.risks} mark="!" color="maybe" /> : null}
            {e.version == null ? <Txt variant="small" color="faint">Bu puan eski yöntemle verildi.</Txt> : null}
          </>
        ) : (
          <Row gap={space.md}>
            <Score score={null} size="lg" />
            <View style={{ flex: 1, gap: space.sm }}>
              <Txt>{`${ai} bu ilanı henüz okumadı.`}</Txt>
              <Button small title="Şimdi okut" icon="refresh" busy={evaluate.isPending} onPress={() => evaluate.mutate(undefined)} style={{ alignSelf: 'flex-start' }} />
            </View>
          </Row>
        )}
        {ats.matched.length || ats.missing.length ? (
          <Stack gap={4} style={{ marginTop: space.xs }}>
            {ats.matched.length ? (
              <Txt variant="small">
                <Txt variant="small" muted>Sende de olanlar: </Txt>
                {ats.matched.join(', ')}
              </Txt>
            ) : null}
            {ats.missing.length ? (
              <Txt variant="small">
                <Txt variant="small" muted>Sende görünmeyenler: </Txt>
                {ats.missing.join(', ')}
              </Txt>
            ) : null}
          </Stack>
        ) : null}
        {ats.signals.length || ats.flags.length ? (
          <Notice kind="warn" icon="shield-outline">{`İlanda dikkat çeken şartlar: ${[...ats.signals, ...ats.flags].join(', ')}`}</Notice>
        ) : null}
        {noProv ? (
          <Notice kind="warn" action={<Button small title="Sağlayıcılar" onPress={() => router.push('/saglayicilar')} />}>
            Bu iş için yapay zeka sağlayıcısı atanmamış.
          </Notice>
        ) : null}
        {e.decision ? (
          <Button small kind="ghost" icon="refresh" title="Yeniden puanla" busy={evaluate.isPending} onPress={() => evaluate.mutate(undefined)} style={{ alignSelf: 'flex-start' }} />
        ) : null}
      </Section>

      <PacketPanel jobId={j.id} company={j.company} title={j.title} />

      <Section title="İlan metni">
        <Txt variant="small" selectable numberOfLines={longDesc && !more ? 14 : undefined}>
          {desc || 'Açıklama yok.'}
        </Txt>
        <Row>
          {longDesc ? <Button small kind="ghost" title={more ? 'Kısalt' : 'Tamamını göster'} onPress={() => setMore(!more)} /> : null}
          {link && !/^mailto:/i.test(link) && Platform.OS === 'android' ? (
            <Button small kind="ghost" icon="open-outline" title="Tarayıcıda aç" onPress={() => void Linking.openURL(link)} />
          ) : null}
        </Row>
      </Section>

      <ConfirmSheet visible={askSkip} title="İlan geçilsin mi?" text="Akıştan kalkar. Tümü filtresinde görünmeye devam eder." confirmLabel="Geç" danger busy={skip.isPending} onClose={() => setAskSkip(false)} onConfirm={() => skip.mutate(undefined)} />
      <ConfirmSheet
        visible={askHr}
        title="İK'ya yazılsın mı?"
        text="Şirketin İK kişileri aranır, e-posta ve LinkedIn daveti taslakları Onay kuyruğuna düşer. Sen onaylamadan hiçbir şey gönderilmez."
        confirmLabel="Taslak hazırla"
        busy={hr.isPending}
        onClose={() => setAskHr(false)}
        onConfirm={() => hr.mutate(undefined)}
      />
    </Screen>
  );
}
