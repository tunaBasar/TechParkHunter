/** Platformlar ekranının kaynak aç/kapa ve iş alarmı bölümleri (eski Kaynaklar ekranı). */
import { View } from 'react-native';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '@/api';
import type { Alert, Source } from '@/api/schemas';
import { fmtDateTime } from '@/lib/format';
import { useAction } from '@/lib/hooks';
import { space } from '@/theme';
import { Button, Card, Empty, ErrorBox, Loading, Pill, Row, SectionTitle, Toggle, Txt } from '@/ui';

export function SourceRow({ s, onToggle }: { s: Source; onToggle: (v: boolean) => void }) {
  const lastRun = s.last_run as { at?: string; status?: string; found?: number } | null | undefined;
  return (
    <Row style={{ paddingVertical: space.md }}>
      <View style={{ flex: 1 }}>
        <Txt weight="600">{s.name || s.id}</Txt>
        {lastRun?.at ? <Txt variant="tiny" muted>{`Son: ${fmtDateTime(lastRun.at)}`}</Txt> : null}
      </View>
      <Toggle value={s.enabled} onChange={onToggle} label={`${s.name} kaynağı`} />
    </Row>
  );
}

export function useSourceToggle() {
  const qc = useQueryClient();
  return useAction(({ id, enabled }: { id: string; enabled: boolean }) => api.jobs.setSource(id, { enabled }), {
    // Kapalı kaynağın ilanları listelerden gizlenir, açılınca döner: ilan sorguları da tazelenir.
    invalidate: [['sources'], ['jobs'], ['recommendations'], ['batch']],
    onError: () => {
      void qc.invalidateQueries({ queryKey: ['sources'] });
    },
  });
}

export function SourcesSection() {
  const src = useQuery({ queryKey: ['sources'], queryFn: api.jobs.sources });
  const toggle = useSourceToggle();
  return (
    <>
      <SectionTitle>Kaynaklar</SectionTitle>
      {src.isLoading ? (
        <Loading rows={3} />
      ) : src.isError ? (
        <ErrorBox error={src.error} onRetry={() => src.refetch()} />
      ) : (
        <Card style={{ paddingVertical: 0 }}>
          {(src.data?.sources ?? []).map((s) => (
            <SourceRow key={s.id} s={s} onToggle={(enabled) => toggle.mutate({ id: s.id, enabled })} />
          ))}
        </Card>
      )}
    </>
  );
}

export function AlertsSection() {
  const al = useQuery({ queryKey: ['alerts'], queryFn: api.alerts.list });
  const decide = useAction(({ a, ok }: { a: Alert; ok: boolean }) => api.alerts.decide(a.id, ok), {
    invalidate: [['alerts']],
  });
  const alerts = al.data?.alerts ?? [];
  const suggested = alerts.filter((a) => a.status === 'proposed');
  const active = alerts.filter((a) => a.status === 'active' || a.status === 'approved');

  return (
    <>
      <SectionTitle>Önerilen iş alarmları</SectionTitle>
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
            <Txt variant="small" muted>{[a.site, a.location].filter(Boolean).join(', ')}</Txt>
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
                  <Txt variant="tiny" muted>{[a.site, a.location].filter(Boolean).join(', ')}</Txt>
                  {a.last_error ? <Txt variant="tiny" color="danger">{a.last_error}</Txt> : null}
                </View>
                <Pill label={a.status === 'active' ? 'Aktif' : 'Kurulacak'} tone="apply" />
              </Row>
            ))}
          </Card>
        </>
      ) : null}
    </>
  );
}
