// Uygulama içi (WebView) site girişi. Web/masaüstünde ekran uzak tarayıcıya yönlendirir.
import { Redirect, useLocalSearchParams } from 'expo-router';
import { z } from 'zod';
import WebLoginScreen from '@/features/weblogin/WebLoginScreen';

// ac=uye: site doğrulama istiyor, üye sayfası açılır ki kullanıcı doğrulamayı görsün.
const Params = z.object({ site: z.string().min(1), ac: z.string().optional() });

export default function WebLoginRoute() {
  const p = Params.safeParse(useLocalSearchParams());
  if (!p.success) return <Redirect href="/" />;
  return <WebLoginScreen site={p.data.site} verify={p.data.ac === 'uye'} />;
}
