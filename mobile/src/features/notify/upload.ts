/**
 * Yakalanan bildirimleri sunucuya yükler: 50'şer, başarıda ack. Başarısızsa kayıtlar kuyrukta kalır.
 * Sunucu ucu yoksa (404/405) sessizce durur; kuyruk korunur.
 */
import { api } from '@/api';
import { ApiError } from '@/api/client';
import * as Native from '../../../modules/tph-notify';
import { appName } from './apps';
import { notifyCaptureEnabled } from './enabled';

export const BATCH = 50;
const MAX_ROUNDS = 5;

export type UploadDeps = {
  drain: (limit: number) => Native.CapturedItem[];
  ack: (ids: string[]) => number;
  post: (items: Parameters<typeof api.alerts.uploadNotifications>[0]) => Promise<unknown>;
};

const defaultDeps: UploadDeps = {
  drain: Native.drain,
  ack: Native.ack,
  post: (items) => api.alerts.uploadNotifications(items),
};

export function toPayload(it: Native.CapturedItem) {
  return {
    package: it.package,
    app: appName(it.package),
    title: (it.title ?? '').slice(0, 300),
    text: (it.text ?? '').slice(0, 2000),
    posted_at: new Date(Number(it.posted_at) || 0).toISOString(),
  };
}

export type UploadResult = { uploaded: number; skipped?: 'unsupported' | 'error' };

let running: Promise<UploadResult> | null = null;

/** "Ara" çalışmasından önce ve uygulama öne gelince çağrılır. Aynı anda tek yükleme. */
export function uploadCapturedNotifications(deps: UploadDeps = defaultDeps): Promise<UploadResult> {
  if (deps === defaultDeps && !notifyCaptureEnabled()) return Promise.resolve({ uploaded: 0 });
  if (running) return running;
  running = run(deps).finally(() => {
    running = null;
  });
  return running;
}

async function run(deps: UploadDeps): Promise<UploadResult> {
  let uploaded = 0;
  for (let round = 0; round < MAX_ROUNDS; round++) {
    const batch = deps.drain(BATCH);
    if (!batch.length) break;
    try {
      await deps.post(batch.map(toPayload));
    } catch (e) {
      const unsupported = e instanceof ApiError && (e.status === 404 || e.status === 405);
      return { uploaded, skipped: unsupported ? 'unsupported' : 'error' };
    }
    deps.ack(batch.map((b) => b.id));
    uploaded += batch.length;
    if (batch.length < BATCH) break;
  }
  return { uploaded };
}
