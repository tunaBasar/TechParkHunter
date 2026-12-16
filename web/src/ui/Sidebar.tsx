import { Ionicons } from '@expo/vector-icons';
import { usePathname, useRouter, type Href } from 'expo-router';
import { Image, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { useUnreadCount } from '@/features/notifications';
import { showFriends } from '@/lib/account';
import { useAuth } from '@/lib/auth';
import { family, font, radius, space, useTheme } from '@/theme';
import type { IconName } from '@/ui';

type Item = { href: Href; label: string; icon: IconName; match: (p: string) => boolean };
const eq = (x: string) => (p: string) => p === x;

const MAIN: Item[] = [
  { href: '/', label: 'Bugün', icon: 'sunny-outline', match: (p) => p === '/' || p.startsWith('/ilan') },
  { href: '/basvurular', label: 'Başvurularım', icon: 'briefcase-outline', match: eq('/basvurular') },
  { href: '/kuyruk' as Href, label: 'Onay bekleyenler', icon: 'mail-outline', match: eq('/kuyruk') },
  { href: '/kampanya' as Href, label: 'Teknokent kampanyası', icon: 'business-outline', match: eq('/kampanya') },
  { href: '/bildirimler', label: 'Bildirimler', icon: 'notifications-outline', match: eq('/bildirimler') },
];
const ME: Item[] = [
  { href: '/basvuran', label: 'Başvuran bilgileri', icon: 'id-card-outline', match: eq('/basvuran') },
  { href: '/kayitli-cevaplar' as Href, label: 'Kayıtlı cevaplar', icon: 'chatbox-ellipses-outline', match: eq('/kayitli-cevaplar') },
  { href: '/hayat-belgesi', label: 'Hayat Belgesi', icon: 'document-text-outline', match: eq('/hayat-belgesi') },
  { href: '/profil', label: 'Arama Profili', icon: 'compass-outline', match: eq('/profil') },
  { href: '/saglayicilar', label: 'Sağlayıcılar', icon: 'hardware-chip-outline', match: eq('/saglayicilar') },
  { href: '/kaynaklar' as Href, label: 'Kaynaklar', icon: 'layers-outline', match: eq('/kaynaklar') },
  { href: '/claude', label: "Claude Desktop'a bağla", icon: 'extension-puzzle-outline', match: eq('/claude') },
  { href: '/hesap' as Href, label: 'Hesap', icon: 'person-circle-outline', match: eq('/hesap') },
  { href: '/ayarlar', label: 'Ayarlar', icon: 'settings-outline', match: eq('/ayarlar') },
  { href: '/kurulum', label: 'Kurulum', icon: 'rocket-outline', match: eq('/kurulum') },
];

/** Masaüstü yan menüsü (esas düzen): dar pencerede alt sekmeler ve Ben ekranı bunun yerine geçer. */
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
          { backgroundColor: on ? c.surface2 : pressed || hovered ? c.surface2 : 'transparent' },
        ]}
      >
        <Ionicons name={on ? (String(it.icon).replace('-outline', '') as IconName) : it.icon} size={18} color={on ? c.text : c.muted} />
        <Text style={[styles.label, { color: on ? c.text : c.muted, fontFamily: family[on ? '600' : '500'] }]} numberOfLines={1}>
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
    <View accessibilityRole="navigation" style={[styles.wrap, { backgroundColor: c.bg, borderColor: c.border, paddingTop: insets.top + space.lg }]}>
      <View style={styles.brand}>
        <Image source={require('../../assets/icon.png')} style={styles.logo} accessible={false} />
        <Text style={[styles.brandText, { color: c.text }]}>TechPark Hunter</Text>
      </View>
      <ScrollView contentContainerStyle={{ gap: 2, paddingBottom: space.xl }}>
        {MAIN.map(row)}
        <Text style={[styles.section, { color: c.faint }]}>Ben</Text>
        {ME.map(row)}
        {showFriends(user) ? row({ href: '/arkadaslar' as Href, label: 'Arkadaşlar', icon: 'people-outline', match: eq('/arkadaslar') }) : null}
      </ScrollView>
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { width: 240, borderRightWidth: StyleSheet.hairlineWidth, paddingHorizontal: space.md },
  brand: { flexDirection: 'row', alignItems: 'center', gap: space.sm, paddingHorizontal: space.sm, marginBottom: space.lg },
  logo: { width: 28, height: 28, borderRadius: 6 },
  brandText: { fontSize: font.title, fontFamily: family['600'], letterSpacing: -0.2 },
  item: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 38, paddingHorizontal: space.md, borderRadius: radius.sm },
  label: { fontSize: font.small + 1, flex: 1 },
  section: { fontSize: font.tiny, fontFamily: family['500'], marginTop: space.lg, marginBottom: space.xs, paddingHorizontal: space.md },
  badge: { minWidth: 20, height: 20, borderRadius: 10, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 5 },
  badgeText: { color: '#fff', fontSize: 11, fontFamily: family['600'] },
});
