// Uygulama içi tarayıcı: /tarayici?job_id=&url=  (Android; web'de bilgi ekranı)
import { Redirect, useLocalSearchParams } from 'expo-router';
import { z } from 'zod';
import BrowserScreen from '@/features/browser/BrowserScreen';

const Params = z
  .object({
    job_id: z.string().min(1).optional(),
    url: z.string().regex(/^https?:\/\//i).optional().catch(undefined),
  })
  .refine((p) => p.job_id || p.url);

export default function BrowserRoute() {
  const p = Params.safeParse(useLocalSearchParams());
  if (!p.success) return <Redirect href="/" />;
  return <BrowserScreen jobId={p.data.job_id} url={p.data.url} />;
}
