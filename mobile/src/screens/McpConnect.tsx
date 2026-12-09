import { useState } from 'react';
import * as Clipboard from 'expo-clipboard';
import { useQuery } from '@tanstack/react-query';
import { api } from '@/api';
import type { McpClient } from '@/api/schemas';
import { fmtDateTime } from '@/lib/format';
import { useAction, useRefresh } from '@/lib/hooks';
import { useAuth } from '@/lib/auth';
import { Button, Card, ConfirmSheet, Empty, ErrorBox, Loading, Notice, Row, Screen, SectionTitle, Stack, Txt } from '@/ui';
import { useToast } from '@/ui/Toast';
import { View } from 'react-native';

const STEPS = [
  'claude.ai ya da telefondaki Claude uygulamasında Settings > Connectors sayfasını aç.',
  '“Add custom connector” de, adı “TechPark Hunter” yaz.',
  'Aşağıdaki bağlayıcı adresini yapıştır, ekle. OAuth alanlarını boş bırak, kayıt kendiliğinden yapılır.',
  'Açılan sayfada uygulama şifreni gir ve “İzin ver”e bas.',
];
const when = (s: number | null) => (s ? fmtDateTime(s) : 'henüz yok');

export default function McpConnect() {
  const toast = useToast();
  const { server } = useAuth();
  const info = useQuery({ queryKey: ['mcp', 'info'], queryFn: api.mcp.info });
  const clients = useQuery({ queryKey: ['mcp', 'clients'], queryFn: api.mcp.clients });
  const refresh = useRefresh(() => Promise.all([info.refetch(), clients.refetch()]));
  const [target, setTarget] = useState<McpClient | null>(null);
  const url = info.data ? (info.data.configured ? info.data.url : `${server}/mcp`) : '';
  const revoke = useAction((c: McpClient) => api.mcp.revoke(c.client_id), { ok: 'Erişim iptal edildi.', invalidate: [['mcp', 'clients']], onSuccess: () => setTarget(null) });

  async function copy() {
    await Clipboard.setStringAsync(url);
    toast('Adres kopyalandı.');
  }

  return (
    <Screen refresh={refresh} keyboard={false}>
      <Txt muted>Claude'dan ilanlarına, başvuru geçmişine ve Arama Profiline bakabilir, taslak hazırlatabilirsin. Mail ve mesajlar yine yalnızca Onay ekranından gider.</Txt>
      {info.isLoading ? (
        <Loading rows={2} />
      ) : info.isError ? (
        <ErrorBox error={info.error} onRetry={() => info.refetch()} />
      ) : (
        <>
          {!url.startsWith('https://') ? <Notice kind="warn">Adres HTTPS değil. claude.ai yalnızca HTTPS bağlayıcıları kabul eder. Sunucuda MCP_PUBLIC_URL ayarını https adresinle doldur.</Notice> : null}
          <Card>
            <Txt variant="small" weight="700">Bağlayıcı adresi</Txt>
            <Txt selectable>{url}</Txt>
            <Button title="Adresi kopyala" icon="copy-outline" kind="primary" onPress={copy} />
          </Card>
          <SectionTitle>claude.ai'ye ekleme</SectionTitle>
          <Card>
            {STEPS.map((s, i) => (
              <Row key={s} style={{ alignItems: 'flex-start' }}>
                <Txt weight="700">{`${i + 1}.`}</Txt>
                <Txt style={{ flex: 1 }}>{s}</Txt>
              </Row>
            ))}
          </Card>
          <SectionTitle>Bağlı istemciler</SectionTitle>
          {clients.isLoading ? (
            <Loading rows={1} />
          ) : clients.isError ? (
            <ErrorBox error={clients.error} onRetry={() => clients.refetch()} />
          ) : !clients.data?.length ? (
            <Empty icon="link-outline" title="Bağlı istemci yok">Claude'u bağlayınca burada görünür.</Empty>
          ) : (
            clients.data.map((c) => (
              <Card key={c.client_id}>
                <Row>
                  <View style={{ flex: 1 }}>
                    <Txt variant="title">{c.name}</Txt>
                    <Txt variant="tiny" muted>{`Bağlandı: ${when(c.connected_at)}, Son kullanım: ${when(c.last_used_at)}`}</Txt>
                  </View>
                  <Button small kind="danger" title="İptal et" onPress={() => setTarget(c)} />
                </Row>
              </Card>
            ))
          )}
          <Card>
            <Stack gap={6}>
              <Txt weight="700">Güvenlik sınırları</Txt>
              <Txt variant="tiny" muted>Claude bu bağlayıcıyla mail/davet gönderemez, onay veremez, form dolduramaz, “başvuruldu” işaretleyemez, sırlara ve sağlayıcı anahtarlarına erişemez, limitleri değiştiremez. Hayat Belgesine doğrudan yazamaz, yalnızca onayına düşen öneri bırakır.</Txt>
              {info.data?.tools.length ? <Txt variant="tiny" muted>{`Açık araçlar: ${info.data.tools.join(', ')}`}</Txt> : null}
            </Stack>
          </Card>
        </>
      )}
      <ConfirmSheet visible={!!target} danger title="Erişim iptal edilsin mi?" text={`“${target?.name ?? ''}” bağlantısı hemen kesilir. Yeniden bağlamak için Claude'da bağlayıcıyı tekrar yetkilendirmen gerekir.`} confirmLabel="Erişimi iptal et" busy={revoke.isPending} onClose={() => setTarget(null)} onConfirm={() => target && revoke.mutate(target)} />
    </Screen>
  );
}
