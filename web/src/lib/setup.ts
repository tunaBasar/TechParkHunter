import { useEffect, useState } from 'react';
import { getItem, setItem, SETUP_KEY } from '@/lib/storage';

const listeners = new Set<(v: boolean) => void>();
let cached: boolean | null = null;

/** Sihirbaz bitti ya da atlandı: tüm dinleyiciler haberdar olur. */
export async function markSetupDone() {
  cached = true;
  await setItem(SETUP_KEY, '1');
  listeners.forEach((l) => l(true));
}

/** null: henüz okunmadı. İlk açılışta false, sihirbaz bitince ya da atlanınca true. */
export function useSetupDone(): boolean | null {
  const [done, setDone] = useState<boolean | null>(cached);
  useEffect(() => {
    listeners.add(setDone);
    if (cached === null) getItem(SETUP_KEY).then((v) => { cached = !!v; setDone(!!v); }).catch(() => setDone(true));
    return () => void listeners.delete(setDone);
  }, []);
  return done;
}
