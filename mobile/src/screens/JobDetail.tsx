import { useLayoutEffect, useState } from 'react';
import { View } from 'react-native';
import { useNavigation, useRouter } from 'expo-router';
import { useQuery } from '@tanstack/react-query';
import { api } from '@/api';
import { ApiError } from '@/api/client';
import { ago, atsOf, errMsg, evalOf, meta, signed, sourceName, type FitItem } from '@/lib/format';
import { useAction, useRefresh } from '@/lib/hooks';
import { space, scoreBand, useTheme } from '@/theme';
import { Button, ConfirmSheet, ErrorBox, Loading, Notice, Row, Score, Screen, Section, Stack, Txt } from '@/ui';
import { CompanyLogo } from '@/ui/CompanyLogo';
import PacketPanel, { PacketLine, useCreatePacket, usePacket } from './PacketPanel';
import { useAuth } from '@/lib/auth';
import { downloadCv, downloadText } from '@/lib/cvCache';
import { EXTENSION_PAGE, extensionInstalled } from '@/features/desktop/install';
import { useToast } from '@/ui/Toast';

export const APPLY_NOTE = 'Eklenti formu doldurur, gönder düğmesine sen basarsın.';

/** Adresi yeni sekmede açar (masaüstü tarayıcı). */
export function openTab(url: string) {
  window.open(url, '_blank', 'noopener,noreferrer');
}

/** Başvur düğmesinin yanındaki satırlar: paket indirme ve eklenti notu. */
export function ApplyHelp({ jobId, company, title }: { jobId: string; company: string; title: string }) {
  const { server } = useAuth();
  const toast = useToast();
  const pk = usePacket(jobId).data;
  const [busy, setBusy] = useState(false);
  const ready = !!pk && (pk.status === 'ready' || pk.status === 'applied');
  const base = `${company || 'ilan'} - ${title}`;
  const cv = async () => {
    if (!pk) return;
    setBusy(true);
    try {
      await downloadCv(pk.id, `CV - ${base}`);
    } catch (e) {
      toast(errMsg(e), 'err');
    } finally {
      setBusy(false);
    }
  };
  return (
    <Stack gap={space.xs}>
      {ready ? (
        <Row style={{ flexWrap: 'wrap', justifyContent: 'center' }}>
          <Button small icon="download-outline" title="CV (PDF)" busy={busy} disabled={!pk.cv_url} onPress={() => void cv()} />
          <Button small icon="download-outline" title="Ön yazı" disabled={!pk.cover_letter.trim()} onPress={() => downloadText(pk.cover_letter, `Ön yazı - ${base}`)} />
        </Row>
      ) : null}
      <Txt variant="small" muted style={{ textAlign: 'center' }}>{APPLY_NOTE}</Txt>
      {extensionInstalled() ? null : (
        <Button small kind="ghost" icon="extension-puzzle-outline" title="Eklentiyi kur" onPress={() => openTab(`${server.replace(/\/+$/, '')}${EXTENSION_PAGE}`)} style={{ alignSelf: 'center' }} />
      )}
    </Stack>
  );
}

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

/** Puan dökümü: büyük puan ve karar, artılar, eksiler, notlar. */
export function FitBreakdown({ score, items, notes, verdict }: { score: number | null; base?: number; items: FitItem[]; notes: string[]; verdict?: string }) {
  const plus = items.filter((x) => x.points > 0).sort((a, b) => b.points - a.points);
  const minus = items.filter((x) => x.points < 0).sort((a, b) => a.points - b.points);
  return (
    <Stack gap={space.lg}>
      <Row gap={space.md} style={{ alignItems: 'center' }}>
        <Score score={score} size="lg" bare={!!verdict} />
        {verdict ? (
          <Txt variant="title" style={{ flex: 1 }} color={score != null ? scoreBand(score) : 'text'}>
            {verdict}
          </Txt>
        ) : null}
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
          <Txt variant="small" weight="600" muted>Notlar</Txt>
          <Lines items={notes} mark="·" color="muted" />
        </Stack>
      ) : null}
    </Stack>
  );
}

type AtsInfo = ReturnType<typeof atsOf>;
const hasAtsNew = (a: AtsInfo) => a.baseScore != null || a.potentialScore != null || a.packetScore != null;

/** ATS önce/sonra, eklenebilir ve eksik beceriler. Yeni alanlar yoksa gizli (eski sunucu). */
export function AtsSummary({ ats }: { ats: AtsInfo }) {
  const { c } = useTheme();
  if (!hasAtsNew(ats)) return null;
  const from = ats.baseScore ?? ats.score;
  const to = ats.potentialScore;
  const addable = ats.packetAdded.length ? ats.packetAdded : ats.addable;
  const missing = ats.packetScore != null && ats.stillMissing.length ? ats.stillMissing : ats.missing;
  return (
    <Section title="ATS">
      <View style={{ gap: 4 }} testID="ats-summary">
        {from != null ? (
          <Txt weight="600" style={{ color: c.primary }}>
            {to != null && ats.packetScore == null ? `ATS ${from} → ${to}` : `ATS ${from}`}
          </Txt>
        ) : null}
        {ats.packetScore != null ? <Txt weight="600">{`Gönderilecek CV: ${ats.packetScore}`}</Txt> : null}
        {addable.length ? <Txt variant="small">{`Eklenebilir: ${addable.join(', ')}`}</Txt> : null}
        {missing.length ? <Txt variant="small" color="muted">{`Hayat Belgende yok: ${missing.join(', ')}`}</Txt> : null}
        {ats.aiCalls ? <Txt variant="small" color="faint">{`${ats.aiCalls} yapay zeka çağrısı`}</Txt> : null}
      </View>
    </Section>
  );
}

/** Beceri çipleri: eşleşenler vurgulu, eksikler sönük. Veri yoksa gizli. */
export function SkillChips({ matched, missing }: { matched: string[]; missing: string[] }) {
  const { c } = useTheme();
  if (!matched.length && !missing.length) return null;
  const chip = (t: string, on: boolean) => (
    <View
      key={(on ? 'm' : 'x') + t}
      testID={on ? 'skill-matched' : 'skill-missing'}
      style={{
        paddingHorizontal: 12,
        paddingVertical: 6,
        borderRadius: 999,
        backgroundColor: on ? c.primarySoft : 'transparent',
        borderWidth: on ? 0 : 1,
        borderColor: c.border,
      }}
    >
      <Txt variant="small" weight={on ? '600' : '400'} style={{ color: on ? c.primary : c.muted }}>
        {t}
      </Txt>
    </View>
  );
  return (
    <Section title="Beceriler">
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space.sm }}>
        {matched.map((t) => chip(t, true))}
        {missing.map((t) => chip(t, false))}
      </View>
    </Section>
  );
}

/** `embedded`: masaüstünde Akış'ın sağ panelinde; başlığı değiştirmez, geçince `onSkipped` çağrılır. */
export default function JobDetail({ id, embedded, onSkipped }: { id: string; embedded?: boolean; onSkipped?: () => void }) {
  const { c } = useTheme();
  const router = useRouter();
  const navigation = useNavigation();
  const [noProv, setNoProv] = useState(false);
  const [askSkip, setAskSkip] = useState(false);
  const [askHr, setAskHr] = useState(false);
  const [more, setMore] = useState(false);
  const q = useQuery({ queryKey: ['job', id], queryFn: () => api.jobs.get(id) });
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
  const evaluate = useAction(() => api.jobs.evaluate(id, true), { ok: 'Puanlandı', invalidate: [['job', id], ['jobs']], onError: noProvider });
  const skip = useAction(() => api.jobs.patch(id, { status: 'skipped' }), {
    ok: 'Geçildi',
    invalidate: [['jobs']],
    onSuccess: () => (embedded ? onSkipped?.() : router.back()),
  });
  const hr = useAction(() => api.jobs.outreach(id, { force: true, ensure_packet: true }), {
    ok: (r) => {
      const n = r.created?.length ?? 0;
      return n ? `${n} taslak hazır` : r.skipped[0] ? `Taslak yok: ${r.skipped[0]}` : 'İK kişisi bulunamadı';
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
    // Paket yoksa üretim başlar; eklenti hazır olunca CV'yi forma ekler.
    const pk = packet.data;
    if (packet.isSuccess && (!pk || pk.status === 'failed')) createPacket.mutate(!!pk);
    if (link) openTab(link);
  };
  const desc = j.description || '';
  const longDesc = desc.length > 900;

  return (
    <Screen
      refresh={refresh}
      footer={
        <View style={{ flex: 1, gap: space.sm }}>
          <PacketLine jobId={j.id} />
          {emailChannel ? (
            <Button kind="primary" title="İK'ya yaz" icon="mail-outline" onPress={() => setAskHr(true)} />
          ) : (
            <Button
              kind="primary"
              title="Başvur"
              disabled={!link}
              onPress={apply}
              accessibilityLabel="Başvur, başvuru sayfasını yeni sekmede aç"
            />
          )}
          {emailChannel ? null : <ApplyHelp jobId={j.id} company={j.company} title={j.title} />}
          <Row style={{ justifyContent: 'center' }}>
            {link && !/^mailto:/i.test(link) ? (
              <Button small kind="ghost" icon="open-outline" title="İlana git" onPress={() => openTab(j.url || link)} />
            ) : null}
            {emailChannel ? null : <Button small kind="ghost" title="İK'ya yaz" onPress={() => setAskHr(true)} />}
            <Button small kind="ghost" title="Geç" onPress={() => setAskSkip(true)} accessibilityLabel="İlanı geç" />
          </Row>
        </View>
      }
    >
      <Row gap={space.md} style={{ alignItems: 'center' }}>
        <CompanyLogo company={j.company} domain={j.company_domain} size={56} />
        <Stack gap={2} style={{ flex: 1 }}>
          <Txt variant="small" weight="500" muted>
            {j.company || 'Şirket belirtilmemiş'}
          </Txt>
          <Txt variant="h2" accessibilityRole="header" selectable>
            {j.title}
          </Txt>
        </Stack>
      </Row>
      <Txt variant="small" muted>
        {meta(j.location, j.remote ? 'Uzaktan' : '', sourceName(j.source), ago(j.posted_at || j.collected_at))}
      </Txt>
      {j.salary ? (
        <Txt weight="600" style={{ color: c.primary }}>
          {j.salary}
        </Txt>
      ) : null}

      <AtsSummary ats={ats} />
      <SkillChips matched={ats.matched} missing={hasAtsNew(ats) ? [] : ats.missing} />

      <Section title="Uyum">
        {e.prefilter ? (
          <Txt muted>{e.reason ? `Elendi: ${e.reason}` : 'Elendi'}</Txt>
        ) : e.decision && e.breakdown.length ? (
          <FitBreakdown score={e.score} base={e.base} items={e.breakdown} notes={e.notes} verdict={e.gate ? 'Uygun değil' : VERDICT[e.decision]} />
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
          </>
        ) : (
          <Row gap={space.md}>
            <Score score={null} size="lg" />
            <View style={{ flex: 1, gap: space.sm }}>
              <Txt muted>Puanlanmadı</Txt>
              <Button small title="Puanla" icon="refresh" busy={evaluate.isPending} onPress={() => evaluate.mutate(undefined)} style={{ alignSelf: 'flex-start' }} />
            </View>
          </Row>
        )}
        {!e.breakdown.length && (ats.matched.length || ats.missing.length) ? (
          <Stack gap={4} style={{ marginTop: space.xs }}>
            {ats.matched.length ? (
              <Txt variant="small">
                <Txt variant="small" muted>Eşleşen: </Txt>
                {ats.matched.join(', ')}
              </Txt>
            ) : null}
            {ats.missing.length ? (
              <Txt variant="small">
                <Txt variant="small" muted>Eksik: </Txt>
                {ats.missing.join(', ')}
              </Txt>
            ) : null}
          </Stack>
        ) : null}
        {ats.signals.length || ats.flags.length ? (
          <Notice kind="warn" icon="shield-outline">{`Şartlar: ${[...ats.signals, ...ats.flags].join(', ')}`}</Notice>
        ) : null}
        {noProv ? (
          <Notice kind="warn" action={<Button small title="Bağla" onPress={() => router.push('/saglayicilar')} />}>
            Yapay zeka bağlı değil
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
        </Row>
      </Section>

      <ConfirmSheet visible={askSkip} title="İlan geçilsin mi?" text="Tümü filtresinde kalır." confirmLabel="Geç" danger busy={skip.isPending} onClose={() => setAskSkip(false)} onConfirm={() => skip.mutate(undefined)} />
      <ConfirmSheet
        visible={askHr}
        title="İK'ya yazılsın mı?"
        text="Taslaklar Onay bekleyenlere düşer."
        confirmLabel="Taslak hazırla"
        busy={hr.isPending}
        onClose={() => setAskHr(false)}
        onConfirm={() => hr.mutate(undefined)}
      />
    </Screen>
  );
}
