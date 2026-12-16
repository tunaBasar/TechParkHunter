import { Redirect, useLocalSearchParams } from 'expo-router';
import { z } from 'zod';
import JobDetail from '@/screens/JobDetail';

const Params = z.object({ id: z.string().min(1) });

export default function JobRoute() {
  const p = Params.safeParse(useLocalSearchParams());
  if (!p.success) return <Redirect href="/" />;
  return <JobDetail id={p.data.id} />;
}
