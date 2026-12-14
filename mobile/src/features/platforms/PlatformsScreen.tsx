/**
 * Platformlar: her site için uygulamadaki oturum (gizli WebView ile member_url) ve sunucu durumu
 * (GET /api/live/sites/status, "Yeniden dene" = POST /api/live/sites/{site}/check).
 * Sunucuya erişemeyen sitede (Indeed) çerez sunucuya gönderilmez; ilanlar telefondan alınır.
 */
import { useCallback } from 'react';
import { Platform, View } from 'react-native';
import { useFocusEffect, useRouter } from 'expo-router';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Ionicons } from '@expo/vector-icons';
import { api } from '@/api';
import type { LiveSite, SiteStatus } from '@/api/schemas';
import { useAction, useRefresh } from '@/lib/hooks';
import { fmtDateTime } from '@/lib/format';
import { useTheme } from '@/theme';
import { Button, Card, Empty, ErrorBox, Loading, Row, Screen, Txt } from '@/ui';
import { canCheckSession, type PhoneCheckResult } from '@/features/weblogin/nav';
import { checkSessionDetail } from '@/features/weblogin/session';
import { logged } from '@/features/weblogin/checklog';
import { hiddenSupported, useHiddenPage } from '@/features/phonecollect/HiddenPage';
import { usePhoneCollect } from '@/features/phonecollect/PhoneCollect';
import { hiddenQueue } from '@/features/refresh/schedule';
import { SESSION_NOTE, connectButton, lastCheckText, phoneLine, serverLine, type Tone } from './status';
import { usePhoneStatus } from './lastPhone';
import { lastCollectText, stopLine } from '@/features/phonecollect/lastCollect';
import { linkedinAllEmpty } from '@/features/phonecollect/run';
import { ALL_EMPTY_TEXT } from '@/features/phonecollect/linkedin';
import { AlertsSection, SourcesSection } from './SourcesSection';

const TONE_COLOR = { ok: 'apply', warn: 'maybe', err: 'danger', info: 'muted' } as const;
const TONE_ICON = { ok: 'checkmark-circle', warn: 'alert-circle', err: 'close-circle', info: 'ellipse-outline' } as const;

function Line({ label, tone, text }: { label: string; tone: Tone; text: string }) {
  const { c } = useTheme();
  return (
    <Row style={{ alignItems: 'flex-start' }}>
      <Ionicons name={TONE_ICON[tone]} size={18} color={c[TONE_COLOR[tone]]} style={{ marginTop: 1 }} />
      <View style={{ flex: 1 }}>
        <Txt variant="tiny" muted>{label}</Txt>
        <Txt variant="small">{text}</Txt>
      </View>
    </Row>
  );
}

export default function PlatformsScreen() {
  const router = useRouter();
  const qc = useQueryClient();
  const sites = useQuery({ queryKey: ['live-sites'], queryFn: api.live.sites, staleTime: 60_000 });
  const status = useQuery({ queryKey: ['live-status'], queryFn: api.live.status });
  const { element, load, alive } = useHiddenPage();
  const collector = usePhoneCollect();

  /** Tek gizli sayfa: kontroller sırayla çalışır. */
  const probe = useCallback(
    (s: LiveSite) => {
      // member_url yoksa sayfa açılmaz: oturum bilinmiyor.
      if (!canCheckSession(s)) return Promise.resolve<PhoneCheckResult>('unknown');
      return hiddenQueue.run((): Promise<PhoneCheckResult | 'none'> => logged(s.site, checkSessionDetail(s, load, alive)));
    },
    [load, alive],
  );

  const refresh = useRefresh(() =>
    Promise.all([
      sites.refetch(),
      status.refetch(),
      qc.invalidateQueries({ queryKey: ['phone-check'] }),
      qc.invalidateQueries({ queryKey: ['sources'] }),
      qc.invalidateQueries({ queryKey: ['alerts'] }),
    ]),
  );

  // Giriş ekranından dönünce durumları tazele.
  useFocusEffect(
    useCallback(() => {
      void qc.invalidateQueries({ queryKey: ['live-status'] });
    }, [qc]),
  );

  const byStatus = new Map<string, SiteStatus>((status.data ?? []).map((s) => [s.site, s]));

  return (
    <Screen refresh={refresh} keyboard={false}>
      {hiddenSupported ? <Txt variant="small" muted>{SESSION_NOTE}</Txt> : null}
      {sites.isLoading ? (
        <Loading rows={3} />
      ) : sites.isError ? (
        <ErrorBox error={sites.error} onRetry={() => sites.refetch()} />
      ) : !sites.data?.length ? (
        <Empty icon="globe-outline" title="Bağlanabilecek site yok" />
      ) : (
        sites.data.map((s) => (
          <SiteCard
            key={s.site}
            s={s}
            st={byStatus.get(s.site)}
            statusError={status.isError}
            probe={probe}
            collectText={lastCollectText(byStatus.get(s.site), collector.sites[s.site]) ?? undefined}
            stopText={s.site === 'linkedin' ? (stopLine(collector.linkedinStop, Date.now()) ?? (linkedinAllEmpty(collector.last?.summary) ? ALL_EMPTY_TEXT : undefined)) : undefined}
            onConnect={(verify) => router.push({ pathname: '/web-giris/[site]', params: verify ? { site: s.site, ac: 'uye' } : { site: s.site } })}
          />
        ))
      )}
      {status.isError ? <ErrorBox error={status.error} onRetry={() => status.refetch()} /> : null}
      <SourcesSection />
      <AlertsSection />
      {element}
    </Screen>
  );
}

function SiteCard({
  s,
  st,
  statusError,
  probe,
  collectText,
  stopText,
  onConnect,
}: {
  s: LiveSite;
  st: SiteStatus | undefined;
  statusError: boolean;
  probe: (s: LiveSite) => Promise<PhoneCheckResult | 'none'>;
  collectText?: string;
  stopText?: string;
  onConnect: (verify: boolean) => void;
}) {
  const probeSite = useCallback(() => probe(s), [probe, s]);
  const phone = usePhoneStatus(s.site, probeSite, hiddenSupported);
  const check = useAction(() => api.live.check(s.site), { invalidate: [['live-status']] });

  // Son bilinen sonuç hemen gösterilir; işaret ve düğme aynı durumdan gelir.
  const pl = hiddenSupported ? phoneLine(s, phone.shown) : null;
  const sl = statusError ? null : serverLine(s, st);
  const btn = connectButton(hiddenSupported ? phone.shown : undefined, !!sl && st?.last_check?.reason === 'verified', hiddenSupported);
  const checkedText = hiddenSupported ? lastCheckText(phone.known?.at, phone.checking) : null;

  return (
    <Card>
      <Row>
        <Txt variant="title" style={{ flex: 1 }}>{s.label || s.site}</Txt>
        {sl && st?.last_check?.at ? <Txt variant="tiny" muted>{fmtDateTime(st.last_check.at)}</Txt> : null}
      </Row>
      {pl ? <Line label="Uygulama" tone={pl.tone} text={pl.text} /> : null}
      {checkedText ? <Txt variant="tiny" muted>{checkedText}</Txt> : null}
      {sl ? <Line label="Sunucu" tone={sl.tone} text={sl.text} /> : null}
      {!sl && !hiddenSupported ? (
        <Line label="Sunucu" tone="info" text="Yalnız telefondan" />
      ) : null}
      {collectText ? <Txt variant="tiny" muted>{collectText}</Txt> : null}
      {stopText ? <Txt variant="tiny" color="maybe">{stopText}</Txt> : null}
      <Row style={{ flexWrap: 'wrap' }}>
        {Platform.OS !== 'web' ? (
          <Button small kind={btn.primary ? 'primary' : 'secondary'} icon="log-in-outline" title={btn.title} onPress={() => onConnect(phone.shown === 'blocked')} accessibilityLabel={`${s.label || s.site} için bağlan`} />
 ) : null}
        {sl && st?.cookies_present ? (
          <Button small icon="refresh" title="Yeniden dene" busy={check.isPending} onPress={() => check.mutate(undefined)} accessibilityLabel={`${s.label || s.site} sunucu oturumunu yeniden kontrol et`} />
        ) : null}
      </Row>
    </Card>
  );
}
