/** Web hedefi: uygulama içi tarayıcı yalnız Android'de. İlanı yeni sekmede açmayı önerir. */
import { useEffect, useState } from 'react';
import { View } from 'react-native';
import { Stack as RouterStack, router } from 'expo-router';
import { Button, Empty } from '@/ui';
import { space, useTheme } from '@/theme';
import { browserApi } from './api';
import type { BrowserParams } from './BrowserScreen';

export type { BrowserParams };

export default function BrowserScreen({ jobId, url }: BrowserParams) {
  const { c } = useTheme();
  const [target, setTarget] = useState<string | null>(url ?? null);
  useEffect(() => {
    if (url || !jobId) return;
    let alive = true;
    browserApi.fillContext(jobId).then((r) => {
      if (alive && r.ok) setTarget(r.data.job.apply_url || r.data.job.url || null);
    });
    return () => {
      alive = false;
    };
  }, [jobId, url]);
  const safe = target && /^https?:\/\//i.test(target) ? target : null;
  return (
    <View style={{ flex: 1, justifyContent: 'center', padding: space.xl, backgroundColor: c.bg }}>
      <RouterStack.Screen options={{ title: 'Tarayıcı' }} />
      <Empty
        icon="phone-portrait-outline"
        title="Bu özellik Android uygulamasında"
        action={
          <View style={{ gap: space.sm, alignSelf: 'stretch' }}>
            {safe ? (
              <Button kind="primary" icon="open-outline" title="İlanı yeni sekmede aç" onPress={() => window.open(safe, '_blank', 'noopener,noreferrer')} />
            ) : null}
            <Button title="Geri dön" onPress={() => (router.canGoBack() ? router.back() : router.replace('/'))} />
          </View>
        }
      >
        Formu otomatik doldurma telefondaki uygulama içi tarayıcıda çalışır. Masaüstünde ilanı yeni sekmede açıp kendin doldurabilirsin.
      </Empty>
    </View>
  );
}
