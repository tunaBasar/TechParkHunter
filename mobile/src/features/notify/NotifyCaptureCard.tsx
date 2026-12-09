import { useCallback, useEffect, useState } from 'react';
import { AppState, Platform, View } from 'react-native';
import { useQuery } from '@tanstack/react-query';
import { api } from '@/api';
import { fmtDateTime } from '@/lib/format';
import { space } from '@/theme';
import { Button, Card, ListRow, Notice, Stack, Toggle, Txt } from '@/ui';
import * as Native from '../../../modules/tph-notify';
import { KNOWN_APPS, appName, loadAllowed, saveAllowed, toggleAllowed } from './apps';
import { T } from './texts';

type Row = { key: string; app: string; title: string; text: string; at: string | number | null };

/** Son 5: sunucudan; uç yoksa ya da hata varsa yerel kuyruk. */
export function useRecentCaptured() {
  return useQuery({
    queryKey: ['notify', 'recent'],
    queryFn: async (): Promise<Row[]> => {
      try {
        const r = await api.alerts.notifications(5);
        return r.items.slice(0, 5).map((it, i) => ({
          key: `s${i}`, app: it.app || appName(it.package), title: it.title ?? '', text: it.text ?? '', at: it.posted_at ?? null,
        }));
      } catch {
        return Native.recent(5).map((it) => ({ key: it.id, app: appName(it.package), title: it.title, text: it.text, at: it.posted_at }));
      }
    },
  });
}

export function NotifyCaptureCard() {
  const [granted, setGranted] = useState(Native.isAccessGranted());
  const [allowed, setAllowed] = useState<string[]>([]);
  const [help, setHelp] = useState(false);
  const [pending, setPending] = useState(Native.count());
  const recent = useRecentCaptured();

  const refresh = useCallback(() => {
    setGranted(Native.isAccessGranted());
    setPending(Native.count());
  }, []);

  useEffect(() => {
    void loadAllowed().then(setAllowed);
    const sub = AppState.addEventListener('change', (s) => {
      if (s === 'active') {
        refresh();
        void recent.refetch();
      }
    });
    return () => sub.remove();
  }, [refresh, recent]);

  if (Platform.OS !== 'android' || !Native.tphNotifyAvailable) {
    return (
      <Card>
        <Txt muted>{T.androidOnly}</Txt>
      </Card>
    );
  }

  const toggle = (pkg: string, on: boolean) => {
    const next = toggleAllowed(allowed, pkg, on);
    setAllowed(next);
    Native.setAllowedPackages(next);
    void saveAllowed(next);
  };

  return (
    <Card>
      <Stack gap={space.md}>
        <Txt>{T.intro}</Txt>
        <Notice kind={granted ? 'ok' : 'warn'}>{granted ? T.granted : T.denied}</Notice>
        {!granted ? (
          <View style={{ flexDirection: 'row', gap: space.sm, flexWrap: 'wrap' }}>
            <Button title={T.grant} kind="primary" icon="notifications-outline" onPress={() => Native.openAccessSettings()} />
            <Button title={T.cantGrant} kind="ghost" onPress={() => setHelp((h) => !h)} />
          </View>
        ) : null}
        {!granted && help ? (
          <Stack gap={space.xs}>
            <Txt weight="600">{T.restrictedTitle}</Txt>
            {T.restrictedSteps.map((s, i) => (
              <Txt key={s} muted>{`${i + 1}. ${s}`}</Txt>
            ))}
            <Button title={T.openAppInfo} icon="information-circle-outline" onPress={() => Native.openAppDetails()} />
          </Stack>
        ) : null}
        <Txt weight="600">{T.apps}</Txt>
        {KNOWN_APPS.map((a) => (
          <ListRow key={a.package} title={a.name} right={<Toggle label={a.name} value={allowed.includes(a.package)} onChange={(v) => toggle(a.package, v)} />} />
        ))}
        <Txt weight="600">{T.recent}</Txt>
        {recent.data?.length ? (
          recent.data.map((r) => (
            <ListRow key={r.key} icon="briefcase-outline" title={r.title || r.app} subtitle={[r.app, r.at ? fmtDateTime(r.at) : '', r.text].filter(Boolean).join(' · ')} />
          ))
        ) : (
          <Txt muted>{T.none}</Txt>
        )}
        {pending ? <Txt muted>{T.pending(pending)}</Txt> : null}
      </Stack>
    </Card>
  );
}
