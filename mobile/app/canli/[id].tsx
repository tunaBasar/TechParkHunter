// mobile-live hattına ait rota. mobile-core yalnızca iskeleti kurdu.
import { Redirect, useLocalSearchParams } from 'expo-router';
import { z } from 'zod';
import LiveScreen from '@/features/live/LiveScreen';

const Params = z.object({ id: z.string().min(1) });

export default function LiveRoute() {
  const p = Params.safeParse(useLocalSearchParams());
  if (!p.success) return <Redirect href="/" />;
  return <LiveScreen sessionId={p.data.id} />;
}
