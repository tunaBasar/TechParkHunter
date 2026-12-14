/** Her oturum kontrolünün özeti sunucuya yazılır (tanı). Hata kontrolü bozmaz. */
import { api } from '@/api';
import type { PhoneCheckResult } from './nav';
import type { CheckDetail } from './session';

export function postCheckLog(site: string, d: CheckDetail): void {
  api.live.checkLog({ ...d.log, site }).catch(() => {});
}

export async function logged(site: string, p: Promise<CheckDetail>): Promise<PhoneCheckResult> {
  const d = await p;
  postCheckLog(site, d);
  return d.result;
}
