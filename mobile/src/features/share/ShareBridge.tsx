/**
 * Android "Paylaş > TechPark Hunter" (text/plain). Metindeki ilk http(s) adresi ve başlık
 * POST /api/jobs/save-url ile kaydedilir, sonra ilan sayfası açılır.
 */
import { useEffect, useRef } from 'react';
import { Platform } from 'react-native';
import { router } from 'expo-router';
import { useShareIntent } from 'expo-share-intent';
import { useQueryClient } from '@tanstack/react-query';
import { api } from '@/api';
import { ApiError } from '@/api/client';
import { useAuth } from '@/lib/auth';
import { errMsg } from '@/lib/format';
import { useToast } from '@/ui/Toast';
import { parseShared } from './extract';

export function saveErrorText(e: unknown): string {
  if (e instanceof ApiError && (e.status === 404 || e.status === 405)) return 'Sunucu paylaşılan adresleri henüz desteklemiyor. Sunucu güncellenince tekrar dene.';
  return errMsg(e);
}

export function ShareBridge() {
  const { token } = useAuth();
  const toast = useToast();
  const qc = useQueryClient();
  const { hasShareIntent, shareIntent, resetShareIntent } = useShareIntent({ disabled: Platform.OS !== 'android', resetOnBackground: false });
  const working = useRef(false);

  useEffect(() => {
    if (!hasShareIntent || !token || working.current) return;
    const shared = parseShared({ text: shareIntent.text, webUrl: shareIntent.webUrl, title: shareIntent.meta?.title });
    resetShareIntent();
    if (!shared) {
      toast('Paylaşılan metinde ilan adresi yok.', 'err');
      return;
    }
    working.current = true;
    api
      .saveUrl(shared)
      .then((r) => {
        toast(r.created === false ? 'İlan zaten kayıtlıydı.' : 'İlan kaydedildi.');
        void qc.invalidateQueries({ queryKey: ['jobs'] });
        router.push({ pathname: '/ilan/[id]', params: { id: r.job_id } });
      })
      .catch((e) => toast(saveErrorText(e), 'err'))
      .finally(() => {
        working.current = false;
      });
  }, [hasShareIntent, shareIntent, token, resetShareIntent, toast, qc]);
  return null;
}
