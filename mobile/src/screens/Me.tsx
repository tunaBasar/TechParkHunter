import { useRouter, type Href } from 'expo-router';
import { useQuery } from '@tanstack/react-query';
import { api } from '@/api';
import { useAuth } from '@/lib/auth';
import { AppUpdateCard } from '@/features/push';
import { showFriends } from '@/lib/account';
import { Card, ListRow, Pill, Screen, SectionTitle, Txt, type IconName } from '@/ui';

const ITEMS: [Href, string, IconName, string][] = [
  ['/basvuran', 'Başvuran bilgileri', 'id-card-outline', 'Formlara ve CV başlığına girer'],
  ['/kayitli-cevaplar' as Href, 'Kayıtlı cevaplar', 'chatbox-ellipses-outline', 'Formlarda yazdığın cevaplar'],
  ['/hayat-belgesi', 'Hayat Belgesi', 'document-text-outline', 'Belgeler ve zenginleştirme önerileri'],
  ['/profil', 'Arama Profili', 'compass-outline', 'Tercihlerin, her yapay zeka işine eklenir'],
];
export const ACCOUNT: [Href, string, IconName, string][] = [
  ['/hesap' as Href, 'Hesap', 'person-circle-outline', 'Şifre, dışa aktarma, çıkış, hesabı sil'],
];
export const FRIENDS: [Href, string, IconName, string] = ['/arkadaslar' as Href, 'Arkadaşlar', 'people-outline', 'Davetler ve kullanıcılar'];
const SYSTEM: [Href, string, IconName, string][] = [
  ['/saglayicilar', 'Sağlayıcılar', 'hardware-chip-outline', 'Yapay zeka anahtarları ve görev ataması'],
  ['/platformlar' as Href, 'Platformlar', 'link-outline', 'Site girişleri ve oturum durumu'],
  ['/kaynaklar', 'Kaynaklar ve alarmlar', 'radio-outline', 'İlan siteleri ve iş alarmları'],
  ['/firmalar', 'Teknokent firmaları', 'business-outline', 'Firma arama ve detay'],
  ['/claude', 'Claude bağlayıcısı', 'extension-puzzle-outline', 'Claude’dan erişim (MCP)'],
  ['/ayarlar', 'Ayarlar', 'settings-outline', 'Eşikler, saatler, limitler, yedek, çıkış'],
  ['/kurulum', 'Kurulum sihirbazı', 'rocket-outline', 'İlk kurulum adımlarını yeniden aç'],
];

export default function Me() {
  const router = useRouter();
  const { server, user } = useAuth();
  const sug = useQuery({ queryKey: ['suggestions'], queryFn: api.knowledge.suggestions });
  const pending = (sug.data ?? []).filter((s) => s.status === 'pending').length;
  const prov = useQuery({ queryKey: ['providers'], queryFn: api.ai.providers });

  const rows = (list: typeof ITEMS) =>
    list.map(([href, title, icon, sub]) => (
      <ListRow
        key={String(href)}
        icon={icon}
        title={title}
        subtitle={sub}
        chevron
        onPress={() => router.push(href)}
        right={
          href === '/hayat-belgesi' && pending ? (
            <Pill label={`${pending} öneri`} tone="maybe" />
          ) : href === '/saglayicilar' && prov.data && prov.data.length === 0 ? (
            <Pill label="Eksik" tone="danger" />
          ) : null
        }
      />
    ));

  return (
    <Screen keyboard={false}>
      <AppUpdateCard />
      <Card>
        <Txt variant="title">{user?.name ?? ''}</Txt>
        <Txt muted selectable>{user?.email ?? ''}</Txt>
      </Card>
      <Card style={{ paddingVertical: 0 }}>{rows(showFriends(user) ? [...ACCOUNT, FRIENDS] : ACCOUNT)}</Card>
      <SectionTitle>Profilim</SectionTitle>
      <Card style={{ paddingVertical: 0 }}>{rows(ITEMS)}</Card>
      <SectionTitle>Sistem</SectionTitle>
      <Card style={{ paddingVertical: 0 }}>{rows(SYSTEM)}</Card>
      <Txt variant="tiny" muted style={{ textAlign: 'center', marginTop: 8 }}>
        {`Sunucu: ${server}`}
      </Txt>
    </Screen>
  );
}
