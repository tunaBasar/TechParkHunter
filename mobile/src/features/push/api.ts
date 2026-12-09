/** Bildirim / push / sürüm uç noktaları (docs/api_contract.md, backend/app/platform). */
import { z } from 'zod';
import { qs, request } from '@/api/client';

const s = () => z.string().nullish().transform((v) => v ?? '');

export const NotificationItem = z.object({
  id: z.union([z.number(), z.string()]),
  title: s(),
  body: s(),
  url: s(),
  created_at: s(),
  read_at: z.string().nullish().transform((v) => v ?? null),
});
export type NotificationItem = z.infer<typeof NotificationItem>;
export const NotificationList = z.array(NotificationItem);

export const PushStatus = z.object({
  web_push: z.unknown().optional(),
  fcm_configured: z.union([z.boolean(), z.number()]).nullish().transform((v) => Boolean(v)),
  fcm_project_id: z.string().nullish().transform((v) => v ?? null),
  devices: z
    .array(z.object({ platform: s(), app_version: s(), created_at: z.unknown().optional(), last_seen: z.unknown().optional() }).loose())
    .nullish()
    .transform((v) => v ?? []),
});
export type PushStatus = z.infer<typeof PushStatus>;

export const AppVersion = z.object({
  version: z.string().nullish().transform((v) => v ?? null),
  apk_url: z.string().nullish().transform((v) => v ?? null),
  apk_url_notify: z.string().nullish().transform((v) => v ?? null),
  variant: z.enum(['standard', 'notify']).nullish().transform((v) => v ?? 'standard'),
  notes: s(),
  published_at: z.unknown().optional(),
});
export type AppVersion = z.infer<typeof AppVersion>;

const Any = z.unknown();

export const pushApi = {
  notifications: (p: { since?: string; limit?: number } = {}) => request('GET', `/notifications${qs(p)}`, NotificationList),
  markRead: (ids: (number | string)[]) => request('POST', '/notifications/read', z.object({ updated: z.number() }).loose(), { body: { ids } }),
  status: () => request('GET', '/push/status', PushStatus),
  register: (token: string, platform: 'android' | 'ios', app_version: string) =>
    request('POST', '/push/devices', Any, { body: { token, platform, app_version } }),
  unregister: (token: string) => request('DELETE', `/push/devices/${encodeURIComponent(token)}`, Any),
  version: (variant?: 'notify') =>
    request('GET', variant ? `/app/version?variant=${variant}` : '/app/version', AppVersion),
};
