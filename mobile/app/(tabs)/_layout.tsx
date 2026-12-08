import { Ionicons } from '@expo/vector-icons';
import { Redirect, Tabs } from 'expo-router';
import type { ColorValue } from 'react-native';
import { useAuth } from '@/lib/auth';
import { NotificationsBell, useUnreadCount } from '@/features/push';
import { useTheme } from '@/theme';
import { useWide } from '@/lib/layout';
import type { IconName } from '@/ui';

const icon = (name: IconName, active: IconName) =>
  function TabIcon({ color, focused, size }: { color: ColorValue; focused: boolean; size: number }) {
    return <Ionicons name={focused ? active : name} color={color as string} size={size} />;
  };

export default function TabsLayout() {
  const { fresh } = useAuth();
  const { c } = useTheme();
  const unread = useUnreadCount();
  const wide = useWide();
  if (fresh) return <Redirect href="/kurulum" />;
  return (
    <Tabs
      screenOptions={{
        headerStyle: { backgroundColor: c.surface },
        headerTintColor: c.text,
        headerTitleStyle: { fontWeight: '700' },
        tabBarActiveTintColor: c.primary,
        tabBarInactiveTintColor: c.muted,
        tabBarStyle: wide ? { display: 'none' } : { backgroundColor: c.surface, borderTopColor: c.border },
        tabBarLabelStyle: { fontSize: 12, fontWeight: '600' },
        sceneStyle: { backgroundColor: c.bg },
        headerRight: wide ? undefined : () => <NotificationsBell />,
        headerRightContainerStyle: { paddingRight: 8 },
      }}
    >
      <Tabs.Screen name="index" options={{ title: 'Akış', headerTitle: 'Yeni ilanlar', tabBarIcon: icon('list-outline', 'list') }} />
      <Tabs.Screen name="basvurular" options={{ title: 'Başvurular', headerTitle: 'Başvurularım', tabBarIcon: icon('briefcase-outline', 'briefcase') }} />
      <Tabs.Screen name="onay" options={{ title: 'Onay', headerTitle: 'Onay kuyruğu', tabBarIcon: icon('paper-plane-outline', 'paper-plane') }} />
      <Tabs.Screen name="ben" options={{ title: 'Ben', tabBarIcon: icon('person-circle-outline', 'person-circle'), tabBarBadge: unread || undefined }} />
    </Tabs>
  );
}
