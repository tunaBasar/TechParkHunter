import { Ionicons } from '@expo/vector-icons';
import { usePathname, useRouter, type Href } from 'expo-router';
import { Image, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { useUnreadCount } from '@/features/push';
import { showFriends } from '@/lib/account';
import { useAuth } from '@/lib/auth';
import { font, radius, space, useTheme } from '@/theme';
import type { IconName } from '@/ui';

type Item = { href: Href; label: string; icon: IconName; match: (p: string) => boolean };
const eq = (x: string) => (p: string) => p === x;

const MAIN: Item[] = [
  { href: '/', label: 'Akış', icon: 'list-outline', match: (p) => p === '/' || p.startsWith('/ilan') },
  { href: '/basvurular', label: 'Başvurular', icon: 'briefcase-outline', match: eq('/basvurular') },
  { href: '/onay', label: 'Onay', icon: 'paper-plane-outline', match: eq('/onay') },
  { href: '/bildirimler', label: 'Bildirimler', icon: 'notifications-outline', match: eq('/bildirimler') },
];
const ME: Item[] = [
  { href: '/basvuran', label: 'Başvuran bilgileri', icon: 'id-card-outline', match: eq('/basvuran') },
  { href: '/kayitli-cevaplar' as Href, label: 'Kayıtlı cevaplar', icon: 'chatbox-ellipses-outline', match: eq('/kayitli-cevaplar') },
  { href: '/hayat-belgesi', label: 'Hayat Belgesi', icon: 'document-text-outline', match: eq('/hayat-belgesi') },
  { href: '/profil', label: 'Arama Profili', icon: 'compass-outline', match: eq('/profil') },
  { href: '/saglayicilar', label: 'Sağlayıcılar', icon: 'hardware-chip-outline', match: eq('/saglayicilar') },
  { href: '/platformlar' as Href, label: 'Platformlar', icon: 'link-outline', match: eq('/platformlar') },
  { href: '/kaynaklar', label: 'Kaynaklar ve alarmlar', icon: 'radio-outline', match: eq('/kaynaklar') },
  { href: '/firmalar', label: 'Teknokent firmaları', icon: 'business-outline', match: eq('/firmalar') },
  { href: '/claude', label: 'Claude bağlayıcısı', icon: 'extension-puzzle-outline', match: eq('/claude') },
  { href: '/hesap' as Href, label: 'Hesap', icon: 'person-circle-outline', match: eq('/hesap') },
  { href: '/ayarlar', label: 'Ayarlar', icon: 'settings-outline', match: eq('/ayarlar') },
];

/** Geniş ekran yan menüsü: alt sekmelerin ve Ben altındaki ekranların yerine geçer. */
export default function Sidebar() {
  const { c } = useTheme();
  const router = useRouter();
  const path = usePathname();
  const insets = useSafeAreaInsets();
  const unread = useUnreadCount();
  const { user } = useAuth();

  const row = (it: Item) => {
    const on = it.match(path);
    return (
      <Pressable
        key={String(it.href)}
        accessibilityRole="link"
        accessibilityState={{ selected: on }}
        accessibilityLabel={it.label}
        onPress={() => router.navigate(it.href)}
        style={({ pressed, hovered }: { pressed: boolean; hovered?: boolean }) => [
          styles.item,
          { backgroundColor: on ? c.primarySoft : pressed || hovered ? c.surface2 : 'transparent' },
        ]}
      >
        <Ionicons name={on ? (String(it.icon).replace('-outline', '') as IconName) : it.icon} size={20} color={on ? c.onPrimarySoft : c.muted} />
        <Text style={[styles.label, { color: on ? c.onPrimarySoft : c.text, fontWeight: on ? '700' : '500' }]} numberOfLines={1}>
          {it.label}
        </Text>
        {it.href === '/bildirimler' && unread ? (
          <View style={[styles.badge, { backgroundColor: c.danger }]}>
            <Text style={styles.badgeText}>{unread > 99 ? '99+' : unread}</Text>
          </View>
        ) : null}
      </Pressable>
    );
  };

  return (
    <View accessibilityRole="navigation" style={[styles.wrap, { backgroundColor: c.surface, borderColor: c.border, paddingTop: insets.top + space.lg }]}>
      <View style={styles.brand}>
        <Image source={require('../../assets/icon.png')} style={styles.logo} accessible={false} />
        <Text style={[styles.brandText, { color: c.text }]}>TechPark Hunter</Text>
      </View>
      <ScrollView contentContainerStyle={{ gap: 2, paddingBottom: space.xl }}>
        {MAIN.map(row)}
        <Text style={[styles.section, { color: c.muted }]}>Ben</Text>
        {ME.map(row)}
        {showFriends(user) ? row({ href: '/arkadaslar' as Href, label: 'Arkadaşlar', icon: 'people-outline', match: eq('/arkadaslar') }) : null}
      </ScrollView>
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { width: 256, borderRightWidth: StyleSheet.hairlineWidth, paddingHorizontal: space.md },
  brand: { flexDirection: 'row', alignItems: 'center', gap: space.sm, paddingHorizontal: space.sm, marginBottom: space.lg },
  logo: { width: 32, height: 32, borderRadius: 8 },
  brandText: { fontSize: font.title, fontWeight: '800' },
  item: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 44, paddingHorizontal: space.md, borderRadius: radius.sm + 2 },
  label: { fontSize: font.small + 1, flex: 1 },
  section: { fontSize: font.tiny, fontWeight: '700', textTransform: 'uppercase', letterSpacing: 0.6, marginTop: space.lg, marginBottom: space.xs, paddingHorizontal: space.md },
  badge: { minWidth: 20, height: 20, borderRadius: 10, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 5 },
  badgeText: { color: '#fff', fontSize: 11, fontWeight: '700' },
});
