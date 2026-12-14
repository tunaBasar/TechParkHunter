/**
 * Telefondaki son bilinen oturum sonucu, site başına cihazda saklanır. Platformlar açılınca hemen gösterilir,
 * yeniden kontrol arkada sürer. Belirsiz sonuç (zaman aşımı, yarım kalan kontrol) son bileni silmez.
 */
import { useCallback, useEffect, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { getItem, setItem } from '@/lib/storage';
import type { PhoneCheckResult } from '@/features/weblogin/nav';

export type Known = { r: 'logged_in' | 'not_logged_in' | 'blocked'; at: number };
export type Probe = PhoneCheckResult | 'none';

const key = (site: string) => `tph_phone_${site.toLowerCase().replace(/[^a-z0-9_]/g, '_')}`;

export function parseKnown(raw: string | null): Known | null {
  if (!raw) return null;
  try {
    const v = JSON.parse(raw) as Partial<Known>;
    if ((v.r === 'logged_in' || v.r === 'not_logged_in' || v.r === 'blocked') && typeof v.at === 'number') return { r: v.r, at: v.at };
  } catch {
    // bozuk kayıt yok sayılır
  }
  return null;
}

export async function loadKnown(site: string): Promise<Known | null> {
  try {
    return parseKnown(await getItem(key(site)));
  } catch {
    return null;
  }
}

export async function saveKnown(site: string, k: Known): Promise<void> {
  try {
    await setItem(key(site), JSON.stringify(k));
  } catch {
    // saklanamasa da ekran çalışır
  }
}

/** Yeni sonuç kesinse son bileni değiştirir; bilinmiyor ve kontrol yok son bileni korur. */
export function mergeKnown(prev: Known | null, fresh: Probe | undefined, now: number): Known | null {
  if (fresh === 'logged_in' || fresh === 'not_logged_in' || fresh === 'blocked') return { r: fresh, at: now };
  return prev;
}

/** Ekranda gösterilecek sonuç: son bilinen; o yoksa kontrol sürüyorsa 'checking', bitti ise yeni sonuç. */
export function shownPhone(known: Known | null, fresh: Probe | undefined, checking: boolean): Probe | 'checking' | undefined {
  if (known) return known.r;
  if (checking) return 'checking';
  return fresh;
}

/**
 * Site kartının telefon durumu. Kontrol ['phone-check', site] sorgusunda çalışır (yenileme bunu geçersiz kılar);
 * sonuç gelince son bilinen güncellenir ve saklanır.
 */
export function usePhoneStatus(site: string, probe: () => Promise<Probe>, enabled: boolean) {
  const [known, setKnown] = useState<Known | null>(null);
  useEffect(() => {
    let live = true;
    void loadKnown(site).then((k) => {
      if (live && k) setKnown((cur) => (cur && cur.at >= k.at ? cur : k));
    });
    return () => {
      live = false;
    };
  }, [site]);

  const run = useCallback(async () => {
    const r = await probe();
    const next = mergeKnown(null, r, Date.now());
    if (next) {
      setKnown(next);
      await saveKnown(site, next);
    }
    return r;
  }, [probe, site]);

  const q = useQuery({ queryKey: ['phone-check', site], queryFn: run, enabled, staleTime: 5 * 60_000, retry: false });

  // Önbellekten gelen (ekran yeniden açıldı) kesin sonuç da gösterilir.
  const fresh = q.data;
  const updatedAt = q.dataUpdatedAt;
  useEffect(() => {
    if (!updatedAt) return;
    setKnown((cur) => {
      if (cur && cur.at >= updatedAt) return cur;
      return mergeKnown(cur, fresh, updatedAt);
    });
  }, [fresh, updatedAt]);

  const checking = q.isFetching;
  return { known, checking, shown: shownPhone(known, fresh, checking), failed: q.isError };
}
