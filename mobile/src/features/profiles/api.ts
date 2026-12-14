/** Site profilleri uçları. Durum kodu ve `detail` ekrana lazım (409 nedeni, 404 hazırlanmamış). */
import { z } from 'zod';
import { call } from '@/features/browser/api';
import { ProfilePack, type ProfileSite } from './logic';

const Ok = z.unknown();

export const profilesApi = {
  get: (site: ProfileSite) => call('GET', `/profiles/${site}`, ProfilePack),
  prepare: (site: ProfileSite) => call('POST', `/profiles/${site}/prepare`, ProfilePack, site === 'kariyernet' ? { lang: 'tr' } : {}),
  remove: (site: ProfileSite) => call('DELETE', `/profiles/${site}`, Ok),
};

/** Tek satır hata metni. 409: sunucunun nedeni olduğu gibi. */
export function errorLine(status: number, detail: string | null): string {
  const d = (detail ?? '').replace(/\s+/g, ' ').trim();
  if (status === 409) return d || 'Sağlayıcı kullanılamıyor.';
  if (status === 0) return 'Sunucuya ulaşılamadı.';
  if (status === 502) return 'Yapay zeka yanıt vermedi. Sonra dene.';
  return d || 'Hazırlanamadı.';
}
