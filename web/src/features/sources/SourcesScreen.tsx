/** Kaynaklar: ilanların geldiği sunucu kaynakları (aç/kapa) ve e-posta iş alarmları. */
import { useQueryClient } from '@tanstack/react-query';
import { useRefresh } from '@/lib/hooks';
import { Screen, Txt } from '@/ui';
import { AlertsSection, SourcesSection } from './SourcesSection';

export default function SourcesScreen() {
  const qc = useQueryClient();
  const refresh = useRefresh(() =>
    Promise.all([qc.invalidateQueries({ queryKey: ['sources'] }), qc.invalidateQueries({ queryKey: ['alerts'] })]),
  );
  return (
    <Screen refresh={refresh} keyboard={false}>
      <Txt variant="small" muted>İlanlar sunucudaki kaynaklardan ve e-posta iş alarmlarından toplanır. Kapalı kaynağın ilanları listelerde görünmez.</Txt>
      <SourcesSection />
      <AlertsSection />
    </Screen>
  );
}
