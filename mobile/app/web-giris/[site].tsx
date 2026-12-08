// Uygulama içi (WebView) site girişi. Web/masaüstünde ekran uzak tarayıcıya yönlendirir.
import { Redirect, useLocalSearchParams } from 'expo-router';
import { z } from 'zod';
import WebLoginScreen from '@/features/weblogin/WebLoginScreen';

const Params = z.object({ site: z.string().min(1) });

export default function WebLoginRoute() {
  const p = Params.safeParse(useLocalSearchParams());
  if (!p.success) return <Redirect href="/" />;
  return <WebLoginScreen site={p.data.site} />;
}
