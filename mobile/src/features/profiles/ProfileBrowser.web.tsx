/** Web hedefi: uygulama içi tarayıcı yalnız Android'de. */
import { View } from 'react-native';
import { Stack as RouterStack, router } from 'expo-router';
import { Button, Empty } from '@/ui';
import { space, useTheme } from '@/theme';
import { PROFILE_URL, SITE_LABEL, type ProfileSite } from './logic';

export default function ProfileBrowser({ site }: { site: ProfileSite }) {
  const { c } = useTheme();
  return (
    <View style={{ flex: 1, justifyContent: 'center', padding: space.xl, backgroundColor: c.bg }}>
      <RouterStack.Screen options={{ title: SITE_LABEL[site] }} />
      <Empty
        icon="phone-portrait-outline"
        title="Yalnız Android uygulamasında"
        action={
          <View style={{ gap: space.sm, alignSelf: 'stretch' }}>
            <Button kind="primary" icon="open-outline" title="Siteyi yeni sekmede aç" onPress={() => window.open(PROFILE_URL[site], '_blank', 'noopener,noreferrer')} />
            <Button title="Geri dön" onPress={() => (router.canGoBack() ? router.back() : router.replace('/'))} />
          </View>
        }
      />
    </View>
  );
}
