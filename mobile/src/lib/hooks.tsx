import { useCallback, useState } from 'react';
import { RefreshControl } from 'react-native';
import { useMutation, useQueryClient, type QueryKey } from '@tanstack/react-query';
import { useTheme } from '@/theme';
import { useToast } from '@/ui/Toast';
import { errMsg } from './format';

/** Temalı aşağı-çek-yenile. */
export function useRefresh(refetch: () => Promise<unknown>) {
  const { c } = useTheme();
  const [refreshing, setRefreshing] = useState(false);
  const onRefresh = useCallback(async () => {
    setRefreshing(true);
    try {
      await refetch();
    } finally {
      setRefreshing(false);
    }
  }, [refetch]);
  return <RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={c.primary} colors={[c.primary]} progressBackgroundColor={c.surface} />;
}

/**
 * Tek eylem: çalışırken meşgul, bitince toast + ilgili sorguları tazele.
 * `onError` true dönerse varsayılan hata toast'u gösterilmez.
 */
export function useAction<A, R>(
  fn: (arg: A) => Promise<R>,
  opts: { ok?: string | ((r: R) => string | null); invalidate?: QueryKey[]; onSuccess?: (r: R, arg: A) => void; onError?: (e: unknown, arg: A) => boolean | void } = {},
) {
  const qc = useQueryClient();
  const toast = useToast();
  return useMutation({
    mutationFn: fn,
    onSuccess: async (r, arg) => {
      const m = typeof opts.ok === 'function' ? opts.ok(r) : opts.ok;
      if (m) toast(m);
      await Promise.all((opts.invalidate ?? []).map((k) => qc.invalidateQueries({ queryKey: k })));
      opts.onSuccess?.(r, arg);
    },
    onError: (e, arg) => {
      if (opts.onError?.(e, arg)) return;
      toast(errMsg(e), 'err');
    },
  });
}
