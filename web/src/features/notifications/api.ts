/** Uygulama içi bildirim kutusu (GET /api/notifications, POST /api/notifications/read). */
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

export const notifApi = {
  list: (p: { since?: string; limit?: number } = {}) => request('GET', `/notifications${qs(p)}`, NotificationList),
  markRead: (ids: (number | string)[]) => request('POST', '/notifications/read', z.object({ updated: z.number() }).loose(), { body: { ids } }),
};
