import { useEffect, useState } from 'react';
import { Stack, type ErrorBoundaryProps } from 'expo-router';
import * as SplashScreen from 'expo-splash-screen';
import { StatusBar } from 'expo-status-bar';
import { QueryClientProvider } from '@tanstack/react-query';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import { View } from 'react-native';
import { GestureHandlerRootView } from 'react-native-gesture-handler';
import { PushBootstrap } from '@/features/push';
import { PhoneCollectProvider } from '@/features/phonecollect/PhoneCollect';
import { useWide } from '@/lib/layout';
import Sidebar from '@/ui/Sidebar';
import { AuthProvider, useAuth } from '@/lib/auth';
import { bindAppFocus, makeQueryClient } from '@/lib/query';
import { ThemeProvider, useTheme } from '@/theme';
import { ToastProvider } from '@/ui/Toast';
import { Button, Txt } from '@/ui';

SplashScreen.preventAutoHideAsync().catch(() => {});

/** Ekran çökerse gösterilen kart (Expo Router her rota için bunu kullanır). */
export function ErrorBoundary({ error, retry }: ErrorBoundaryProps) {
  return (
    <View style={{ flex: 1, padding: 24, justifyContent: 'center', gap: 12 }}>
      <Txt variant="h2">Bu ekran açılamadı</Txt>
      <Txt muted>{error.message}</Txt>
      <Button title="Tekrar dene" kind="primary" onPress={retry} />
    </View>
  );
}

function RootStack() {
  const { ready, token } = useAuth();
  const { c, dark } = useTheme();
  const wide = useWide();
  useEffect(() => {
    if (ready) SplashScreen.hideAsync().catch(() => {});
  }, [ready]);
  if (!ready) return null;
  const authed = !!token;
  return (
    <View style={{ flex: 1, flexDirection: 'row', backgroundColor: c.bg }}>
      {authed && wide ? <Sidebar /> : null}
      <View style={{ flex: 1 }}>
      <StatusBar style={dark ? 'light' : 'dark'} />
      <Stack
        screenOptions={{
          headerStyle: { backgroundColor: c.surface },
          headerTintColor: c.text,
          headerTitleStyle: { fontWeight: '700' },
          contentStyle: { backgroundColor: c.bg },
          headerBackButtonDisplayMode: 'minimal',
        }}
      >
        <Stack.Protected guard={!authed}>
          <Stack.Screen name="giris" options={{ headerShown: false }} />
        </Stack.Protected>
        <Stack.Protected guard={authed}>
          <Stack.Screen name="(tabs)" options={{ headerShown: false, title: 'Akış' }} />
          <Stack.Screen name="kurulum" options={{ title: 'Kurulum', headerBackVisible: false, gestureEnabled: false }} />
          <Stack.Screen name="ilan/[id]" options={{ title: 'İlan' }} />
          <Stack.Screen name="basvuran" options={{ title: 'Başvuran bilgileri' }} />
          <Stack.Screen name="kayitli-cevaplar" options={{ title: 'Kayıtlı cevaplar' }} />
          <Stack.Screen name="hayat-belgesi" options={{ title: 'Hayat Belgesi' }} />
          <Stack.Screen name="profil" options={{ title: 'Arama Profili' }} />
          <Stack.Screen name="saglayicilar" options={{ title: 'Sağlayıcılar' }} />
          <Stack.Screen name="platformlar" options={{ title: 'Platformlar' }} />
          <Stack.Screen name="kaynaklar" options={{ title: 'Kaynaklar ve alarmlar' }} />
          <Stack.Screen name="firmalar" options={{ title: 'Teknokent firmaları' }} />
          <Stack.Screen name="claude" options={{ title: 'Claude bağlayıcısı' }} />
          <Stack.Screen name="ayarlar" options={{ title: 'Ayarlar' }} />
          <Stack.Screen name="hesap" options={{ title: 'Hesap' }} />
          <Stack.Screen name="arkadaslar" options={{ title: 'Arkadaşlar' }} />
          <Stack.Screen name="canli/[id]" options={{ title: 'Canlı görünüm', gestureEnabled: false }} />
          <Stack.Screen name="web-giris/[site]" options={{ title: 'Giriş', gestureEnabled: false }} />
          <Stack.Screen name="bildirimler" options={{ title: 'Bildirimler' }} />
        </Stack.Protected>
      </Stack>
      </View>
    </View>
  );
}

export default function RootLayout() {
  const [qc] = useState(makeQueryClient);
  useEffect(() => bindAppFocus(), []);
  return (
    <GestureHandlerRootView style={{ flex: 1 }}>
    <SafeAreaProvider>
      <ThemeProvider>
        <QueryClientProvider client={qc}>
          <AuthProvider>
            <ToastProvider>
              <PushBootstrap>
                <PhoneCollectProvider>
                  <RootStack />
                </PhoneCollectProvider>
              </PushBootstrap>
            </ToastProvider>
          </AuthProvider>
        </QueryClientProvider>
      </ThemeProvider>
    </SafeAreaProvider>
    </GestureHandlerRootView>
  );
}
