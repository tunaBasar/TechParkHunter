/**
 * Platformlar: her site için telefondaki oturum (gizli WebView ile kontrol adresi) ve sunucu durumu
 * (GET /api/live/sites/status, "Yeniden dene" = POST /api/live/sites/{site}/check).
 * Sunucuya erişemeyen sitede (Indeed) çerez sunucuya gönderilmez; ilanlar telefondan alınır.
 */
import { useCallback, useRef } from 'react';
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
import { INJECT_PROBE, probeResult, type PhoneCheckResult } from '@/features/weblogin/nav';
import { hiddenSupported, useHiddenPage } from '@/features/phonecollect/HiddenPage';
import { usePhoneCollect } from '@/features/phonecollect/PhoneCollect';
import { phoneLine, serverLine, type Tone } from './status';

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
  const { element, load } = useHiddenPage();
  const chain = useRef<Promise<unknown>>(Promise.resolve());
  const collector = usePhoneCollect();

  /** Tek gizli sayfa: kontroller sırayla çalışır. */
  const probe = useCallback(
    (s: LiveSite) => {
      const p = chain.current.then(async (): Promise<PhoneCheckResult | 'none'> => {
        const m = await load(s.login_url, INJECT_PROBE, 20_000);
        if (!m || typeof m.url !== 'string') return 'unknown';
        return probeResult(s.login_url, { url: m.url, title: typeof m.title === 'string' ? m.title : '', password: m.password === true, logout: m.logout === true });
      });
      chain.current = p.catch(() => undefined);
      return p;
    },
    [load],
  );

  const refresh = useRefresh(() => Promise.all([sites.refetch(), status.refetch(), qc.invalidateQueries({ queryKey: ['phone-check'] })]));

  // Giriş ekranından dönünce durumları tazele.
  useFocusEffect(
    useCallback(() => {
      void qc.invalidateQueries({ queryKey: ['live-status'] });
    }, [qc]),
  );

  const byStatus = new Map<string, SiteStatus>((status.data ?? []).map((s) => [s.site, s]));

  return (
    <Screen refresh={refresh} keyboard={false}>
      <Txt variant="small" muted>
        Sitelere telefondan giriş yap. Sunucunun açabildiği sitelerde oturum sunucuya da aktarılır.
      </Txt>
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
            collectText={s.phone_collect ? collector.last?.text : undefined}
            onConnect={() => router.push({ pathname: '/web-giris/[site]', params: { site: s.site } })}
          />
        ))
      )}
      {status.isError ? <ErrorBox error={status.error} onRetry={() => status.refetch()} /> : null}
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
  onConnect,
}: {
  s: LiveSite;
  st: SiteStatus | undefined;
  statusError: boolean;
  probe: (s: LiveSite) => Promise<PhoneCheckResult | 'none'>;
  collectText?: string;
  onConnect: () => void;
}) {
  const router = useRouter();
  const phone = useQuery({
    queryKey: ['phone-check', s.site],
    queryFn: () => probe(s),
    enabled: hiddenSupported,
    staleTime: 5 * 60_000,
    retry: false,
  });
  const check = useAction(() => api.live.check(s.site), { invalidate: [['live-status']] });
  const remote = useAction(() => api.live.login(s.site), {
    onSuccess: (r) => router.push({ pathname: '/canli/[id]', params: { id: r.session_id } }),
  });

  const phoneState = !hiddenSupported ? undefined : phone.isFetching ? 'checking' : phone.data;
  const pl = hiddenSupported ? phoneLine(s, phoneState) : null;
  const sl = statusError ? null : serverLine(s, st);
  const connected = phone.data === 'logged_in' || st?.last_check?.reason === 'verified';
  const remoteOk = (s as { remote_login?: unknown }).remote_login !== false && s.server_reachable;

  return (
    <Card>
      <Row>
        <Txt variant="title" style={{ flex: 1 }}>{s.label || s.site}</Txt>
        {st?.last_check?.at ? <Txt variant="tiny" muted>{fmtDateTime(st.last_check.at)}</Txt> : null}
      </Row>
      {pl ? <Line label="Telefon" tone={pl.tone} text={pl.text} /> : null}
      {sl ? <Line label="Sunucu" tone={sl.tone} text={sl.text} /> : null}
      {!s.server_reachable && !hiddenSupported ? (
        <Line label="Sunucu" tone="info" text="Bu site yalnızca telefondan bağlanır." />
      ) : null}
      {collectText ? <Txt variant="tiny" muted>{collectText}</Txt> : null}
      <Row style={{ flexWrap: 'wrap' }}>
        {Platform.OS !== 'web' ? (
          <Button small kind={connected ? 'secondary' : 'primary'} icon="log-in-outline" title={connected ? 'Yeniden bağlan' : 'Bağlan'} onPress={onConnect} accessibilityLabel={`${s.label || s.site} için bağlan`} />
        ) : remoteOk ? (
          <Button small icon="desktop-outline" title="Uzak tarayıcıda giriş" busy={remote.isPending} onPress={() => remote.mutate(undefined)} accessibilityLabel={`${s.label || s.site} için uzak tarayıcıda giriş`} />
        ) : null}
        {s.server_reachable && st?.cookies_present ? (
          <Button small icon="refresh" title="Yeniden dene" busy={check.isPending} onPress={() => check.mutate(undefined)} accessibilityLabel={`${s.label || s.site} sunucu oturumunu yeniden kontrol et`} />
        ) : null}
      </Row>
    </Card>
  );
}
