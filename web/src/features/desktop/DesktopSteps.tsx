/** Kurulumun iki masaüstü adımı: uygulamayı yükle ve Claude Desktop'a bağla. */
import { View } from 'react-native';
import { useRouter } from 'expo-router';
import { useQuery } from '@tanstack/react-query';
import { Ionicons } from '@expo/vector-icons';
import { api } from '@/api';
import { space, useTheme } from '@/theme';
import { Button, Card, Row, Txt } from '@/ui';
import { useToast } from '@/ui/Toast';
import { useInstall } from './install';

export const INSTALL_TITLE = 'Masaüstü uygulaması olarak yükle';
export const CLAUDE_TITLE = "Claude Desktop'a bağla";
export const INSTALL_MANUAL = 'Chrome ya da Edge adres çubuğunun sağındaki yükle simgesine bas. Menüden de olur: Kaydet ve paylaş > Uygulamayı yükle.';

function Step({ n, title, done, children }: { n: number; title: string; done: boolean; children: React.ReactNode }) {
  const { c } = useTheme();
  return (
    <Row style={{ alignItems: 'flex-start' }} gap={space.md}>
      <View style={{ width: 28, height: 28, borderRadius: 14, alignItems: 'center', justifyContent: 'center', backgroundColor: done ? c.apply : c.primarySoft }}>
        {done ? <Ionicons name="checkmark" size={16} color="#fff" /> : <Txt weight="700" style={{ color: c.primary }}>{String(n)}</Txt>}
      </View>
      <View style={{ flex: 1, gap: space.sm }}>
        <Txt variant="title">{title}</Txt>
        {children}
      </View>
    </Row>
  );
}

export default function DesktopSteps() {
  const router = useRouter();
  const toast = useToast();
  const { state, install } = useInstall();
  const clients = useQuery({ queryKey: ['mcp', 'clients'], queryFn: api.mcp.clients, retry: false });
  const connected = (clients.data ?? []).length > 0;
  return (
    <Card>
      <Step n={1} title={INSTALL_TITLE} done={state === 'installed'}>
        {state === 'installed' ? (
          <Txt variant="small" muted>Uygulama kendi penceresinde açık.</Txt>
        ) : state === 'prompt' ? (
          <Button
            small
            kind="primary"
            icon="download-outline"
            title="Yükle"
            style={{ alignSelf: 'flex-start' }}
            onPress={() => void install().then((ok) => ok && toast('Yüklendi'))}
          />
        ) : (
          <Txt variant="small" muted>{INSTALL_MANUAL}</Txt>
        )}
      </Step>
      <Step n={2} title={CLAUDE_TITLE} done={connected}>
        <Txt variant="small" muted>
          {connected ? 'Claude bağlı. İlan bulma, puanlama, CV ve kampanya sohbetten yürür.' : 'Claude Desktop bu sunucuya bağlanır, ilanları ve paketleri uygulamadan okur.'}
        </Txt>
        <Button small kind={connected ? 'secondary' : 'primary'} icon="extension-puzzle-outline" title={connected ? 'Bağlantıyı gör' : 'Bağla'} style={{ alignSelf: 'flex-start' }} onPress={() => router.push('/claude')} />
      </Step>
    </Card>
  );
}
