import { Platform, View } from 'react-native';
import { useRouter } from 'expo-router';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '@/api';
import type { Alert, Source } from '@/api/schemas';
import { fmtDateTime } from '@/lib/format';
import { useAction, useRefresh } from '@/lib/hooks';
import { space } from '@/theme';
import { Button, Card, Empty, ErrorBox, Loading, Pill, Row, Screen, SectionTitle, Toggle, Txt } from '@/ui';

// Kaynak türü/kimliği -> canlı giriş sitesi (POST /api/live/login).
const LOGIN_SITE: Record<string, string> = { linkedin: 'linkedin', indeed: 'indeed', kariyernet: 'kariyernet', kariyer: 'kariyernet', youthall: 'youthall' };
export const loginSiteOf = (s: Pick<Source, 'id' | 'type'>) => LOGIN_SITE[s.type] ?? LOGIN_SITE[s.id] ?? null;

/** Telefonda birincil giriş uygulama içi WebView; web/masaüstünde yalnızca uzak tarayıcı. */
export const inAppLogin = Platform.OS !== 'web';

export function SourceRow({ s, onToggle, onLogin, onWebLogin, loginBusy }: { s: Source; onToggle: (v: boolean) => void; onLogin?: () => void; onWebLogin?: () => void; loginBusy?: boolean }) {
  const site = loginSiteOf(s);
  const lastRun = s.last_run as { at?: string; status?: string; found?: number } | null | undefined;
  return (
    <View style={{ paddingVertical: space.md, gap: space.sm }}>
      <Row>
        <View style={{ flex: 1 }}>
          <Txt weight="600">{s.name || s.id}</Txt>
          <Txt variant="tiny" muted>
            {s.needs_browser ? (s.session === 'logged_in' ? 'Oturum açık' : 'Oturum yok, sunucuda giriş gerekli') : 'Girişsiz kaynak'}
            {lastRun?.at ? ` · son: ${fmtDateTime(lastRun.at)}` : ''}
          </Txt>
        </View>
        <Toggle value={s.enabled} onChange={onToggle} label={`${s.name} kaynağı`} />
      </Row>
      {site && onLogin ? (
        inAppLogin && onWebLogin ? (
          <Row>
            <Button small kind="primary" title="Giriş yap" icon="log-in-outline" onPress={onWebLogin} accessibilityLabel={`${s.name} için uygulama içinde giriş yap`} />
            <Button small title="Uzak tarayıcıda giriş" icon="desktop-outline" busy={loginBusy} onPress={onLogin} accessibilityLabel={`${s.name} için sunucu tarayıcısında giriş yap`} />
          </Row>
        ) : (
          <Button small title="Uzak tarayıcıda giriş" icon="log-in-outline" busy={loginBusy} onPress={onLogin} style={{ alignSelf: 'flex-start' }} accessibilityLabel={`${s.name} için sunucu tarayıcısında giriş yap`} />
        )
      ) : null}
    </View>
  );
}

export default function Sources() {
  const router = useRouter();
  const qc = useQueryClient();
  const src = useQuery({ queryKey: ['sources'], queryFn: api.jobs.sources });
  const al = useQuery({ queryKey: ['alerts'], queryFn: api.alerts.list });
  const refresh = useRefresh(() => Promise.all([src.refetch(), al.refetch()]));

  const toggle = useAction(({ id, enabled }: { id: string; enabled: boolean }) => api.jobs.setSource(id, { enabled }), {
    invalidate: [['sources']],
    onError: () => {
      void qc.invalidateQueries({ queryKey: ['sources'] });
    },
  });
  const login = useAction((site: string) => api.live.login(site), {
    onSuccess: (r) => router.push({ pathname: '/canli/[id]', params: { id: r.session_id } }),
  });
  const decide = useAction(({ a, ok }: { a: Alert; ok: boolean }) => api.alerts.decide(a.id, ok), {
    invalidate: [['alerts']],
  });

  const alerts = al.data?.alerts ?? [];
  const suggested = alerts.filter((a) => a.status === 'proposed');
  const active = alerts.filter((a) => a.status === 'active' || a.status === 'approved');

  return (
    <Screen refresh={refresh} keyboard={false}>
      {src.isLoading ? (
        <Loading rows={3} />
      ) : src.isError ? (
        <ErrorBox error={src.error} onRetry={() => src.refetch()} />
      ) : (
        <Card style={{ paddingVertical: 0 }}>
          {(src.data?.sources ?? []).map((s) => (
            <SourceRow
              key={s.id}
              s={s}
              onToggle={(enabled) => toggle.mutate({ id: s.id, enabled })}
              loginBusy={login.isPending && login.variables === loginSiteOf(s)}
              onLogin={() => {
                const site = loginSiteOf(s);
                if (site) login.mutate(site);
              }}
              onWebLogin={() => {
                const site = loginSiteOf(s);
                if (site) router.push({ pathname: '/web-giris/[site]', params: { site } });
              }}
            />
          ))}
        </Card>
      )}

      <SectionTitle>Önerilen iş alarmları</SectionTitle>
      <Txt variant="small" muted>
        Yapay zeka Arama Profiline göre alarm önerir. Onayladığında otomasyon alarmı kurar.
      </Txt>
      {al.isLoading ? (
        <Loading rows={2} />
      ) : al.isError ? (
        <ErrorBox error={al.error} onRetry={() => al.refetch()} />
      ) : suggested.length === 0 ? (
        <Empty icon="notifications-outline" title="Bekleyen alarm önerisi yok" />
      ) : (
        suggested.map((a) => (
          <Card key={String(a.id)}>
            <Txt variant="title">{a.query}</Txt>
            <Txt variant="small" muted>{[a.site, a.location].filter(Boolean).join(' · ')}</Txt>
            {a.reason ? <Txt variant="small">{a.reason}</Txt> : null}
            <Row>
              <Button style={{ flex: 1 }} kind="primary" icon="checkmark" title="Onayla" onPress={() => decide.mutate({ a, ok: true })} />
              <Button style={{ flex: 1 }} icon="close" title="Reddet" onPress={() => decide.mutate({ a, ok: false })} />
            </Row>
          </Card>
        ))
      )}
      {active.length > 0 ? (
        <>
          <SectionTitle>Aktif alarmlar</SectionTitle>
          <Card>
            {active.map((a) => (
              <Row key={String(a.id)} style={{ paddingVertical: space.sm }}>
                <View style={{ flex: 1 }}>
                  <Txt weight="600">{a.query}</Txt>
                  <Txt variant="tiny" muted>{[a.site, a.location].filter(Boolean).join(' · ')}</Txt>
                  {a.last_error ? <Txt variant="tiny" color="danger">{a.last_error}</Txt> : null}
                </View>
                <Pill label={a.status === 'active' ? 'Aktif' : 'Kurulacak'} tone="apply" />
              </Row>
            ))}
          </Card>
        </>
      ) : null}
    </Screen>
  );
}
