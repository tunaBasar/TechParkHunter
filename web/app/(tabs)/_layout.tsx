import { Ionicons } from '@expo/vector-icons';
import { Redirect, Tabs } from 'expo-router';
import type { ColorValue } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { useSetupDone } from '@/lib/setup';
import { NotificationsBell, useUnreadCount } from '@/features/notifications';
import { family, useTheme } from '@/theme';
import { useWide } from '@/lib/layout';
import type { IconName } from '@/ui';

const icon = (name: IconName, active: IconName) =>
  function TabIcon({ color, focused, size }: { color: ColorValue; focused: boolean; size: number }) {
    return <Ionicons name={focused ? active : name} color={color as string} size={size} />;
  };

export default function TabsLayout() {
  const setup = useSetupDone();
  const { c } = useTheme();
  const unread = useUnreadCount();
  const wide = useWide();
  const insets = useSafeAreaInsets();
  if (setup === null) return null;
  if (setup === false) return <Redirect href="/kurulum" />;
  return (
    <Tabs
      screenOptions={{
        headerStyle: { backgroundColor: c.bg },
        headerShadowVisible: false,
        headerTintColor: c.text,
        headerTitleStyle: { fontFamily: family['600'], fontSize: 17 },
        tabBarActiveTintColor: c.text,
        tabBarInactiveTintColor: c.faint,
        tabBarStyle: wide ? { display: 'none' } : { backgroundColor: c.bg, borderTopColor: c.border, elevation: 0, height: 64 + insets.bottom, paddingTop: 4, paddingBottom: insets.bottom + 8 },
        tabBarLabelStyle: { fontSize: 12, lineHeight: 18, paddingBottom: 2, fontFamily: family['500'] },
        tabBarItemStyle: { height: 54 },
        sceneStyle: { backgroundColor: c.bg },
        headerRight: wide ? undefined : () => <NotificationsBell />,
        headerRightContainerStyle: { paddingRight: 8 },
      }}
    >
      <Tabs.Screen name="index" options={{ title: 'Bugün', headerTitle: 'Bugün', tabBarIcon: icon('sunny-outline', 'sunny') }} />
      <Tabs.Screen name="basvurular" options={{ title: 'Başvurularım', headerTitle: 'Başvurularım', tabBarIcon: icon('briefcase-outline', 'briefcase') }} />
      <Tabs.Screen name="ben" options={{ title: 'Ben', tabBarIcon: icon('person-circle-outline', 'person-circle'), tabBarBadge: unread || undefined }} />
    </Tabs>
  );
}
