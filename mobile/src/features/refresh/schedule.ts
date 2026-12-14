/** Telefonda oturum tazeleme kararları. Saf fonksiyonlar (birim testli). */
import { canSendCookies } from '@/features/weblogin/cookies';
export const REFRESH_EVERY_MS = 24 * 3600_000;

/** Site için son kontrol 24 saatten eskiyse (ya da hiç yoksa) kontrol zamanı gelmiştir. */
export function dueForRefresh(last: number | null | undefined, now: number): boolean {
  if (!last || !Number.isFinite(last) || last > now) return true;
  return now - last >= REFRESH_EVERY_MS;
}

export type Phone = 'logged_in' | 'not_logged_in' | 'blocked' | 'unknown' | 'none';

/** Daha önce bağlıydı, şimdi oturum yok: bildirim gerekir. Engel ve belirsiz sonuç bildirim sayılmaz. */
export function sessionDropped(prev: Phone | null | undefined, now: Phone): boolean {
  return prev === 'logged_in' && now === 'not_logged_in';
}

/** Telefonda bağlı, sunucu yeniden bağlanma istiyor, site sunucuya açık: çerezleri sessizce gönder. LinkedIn ve Indeed asla. */
export function shouldResend(site: { site: string; server_reachable: boolean; store_cookies?: boolean }, phone: Phone, needsReconnect: boolean): boolean {
  if (!canSendCookies(site)) return false;
  return phone === 'logged_in' && needsReconnect;
}

/** Kuyruk: aynı anda tek WebView için işleri sırayla çalıştırır. */
export function serialQueue() {
  let tail: Promise<unknown> = Promise.resolve();
  let running = 0;
  let maxRunning = 0;
  return {
    run<T>(fn: () => Promise<T>): Promise<T> {
      const p = tail.then(async () => {
        running += 1;
        maxRunning = Math.max(maxRunning, running);
        try {
          return await fn();
        } finally {
          running -= 1;
        }
      });
      tail = p.catch(() => undefined);
      return p;
    },
    get maxRunning() {
      return maxRunning;
    },
  };
}

/** Gizli WebView kilidi: tazeleme, telefondan toplama ve Platformlar yoklaması sırayla çalışır. */
export const hiddenQueue = serialQueue();
