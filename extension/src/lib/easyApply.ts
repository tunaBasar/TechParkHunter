/** Android ile aynı (mobile/src/features/browser/easyApply.ts kopyası; değişirse ikisi birlikte).
 * Easy Apply onay kartı durum makinesi (saf, birim testli).
 * ready -> (Onayla) approving -> (approvals 200) submitting -> (easy_apply_result) done
 * Sayfa değişirse (gezinme, motorun geçersiz bildirimi, farklı hash) kart geçersiz olur.
 */
export type EaSummary = { company?: string | null; title?: string | null; steps: number; fields_filled: number; cv_file?: string | null };

export type EaState =
  | { k: 'idle' }
  | { k: 'ready'; frameId: string; hash: string; summary: EaSummary; url: string }
  | { k: 'approving'; frameId: string; hash: string; summary: EaSummary; url: string }
  | { k: 'submitting'; frameId: string; hash: string; summary: EaSummary; url: string; approvalId: string; expiresAt: string }
  | { k: 'done'; ok: boolean; text: string }
  | { k: 'refused'; text: string; hash: string }
  | { k: 'invalid'; text: string };

export type EaEvent =
  | { t: 'ready'; frameId: string; hash: string; summary: EaSummary; url: string }
  | { t: 'approve' }
  | { t: 'approved'; approvalId: string; expiresAt: string }
  | { t: 'approve_failed'; status: number; detail?: string | null; retryAfter?: number | null }
  | { t: 'result'; ok: boolean; reason?: string | null }
  | { t: 'page_changed' }
  | { t: 'cancel' };

export const INVALID_TEXT = 'Sayfada değişiklik oldu; onay kartı geçersiz. Son adımı kontrol et, motor yeni bir kart hazırlayacak.';

export function eaErrorText(status: number, detail?: string | null, retryAfter?: number | null): string {
  if (status === 403) return 'Easy Apply modu kapalı. Ayarlar > Easy Apply bölümünden açabilirsin.';
  if (status === 429) {
    const wait = retryAfter && retryAfter > 0 ? ` ${retryAfter >= 120 ? `${Math.ceil(retryAfter / 60)} dakika` : `${Math.ceil(retryAfter)} saniye`} sonra tekrar dene.` : '';
    return `Bugünlük Easy Apply hakkın doldu ya da iki başvuru arası beklemen gerekiyor.${wait}`;
  }
  if (status === 409) return 'Bu ilana ya da firmaya daha önce başvurulmuş; Easy Apply ile tekrar başvurulmaz.';
  if (status === 404) return 'Sunucu Easy Apply onayını henüz desteklemiyor. Gönder\'e kendin basabilirsin.';
  if (status === 0) return 'Sunucuya ulaşılamadı; onay alınamadı.';
  return detail ? `Onay alınamadı: ${detail}` : `Onay alınamadı. Sunucu ${status} döndü.`;
}

const REASON_TR: Record<string, string> = {
  hash_mismatch: 'Sayfa onaydan sonra değişti; başvuru yapılmadı.',
  expired: 'Onayın süresi doldu; başvuru yapılmadı.',
  changed: 'Sayfada değişiklik oldu; başvuru yapılmadı.',
  used: 'Bu onay zaten kullanıldı.',
};

export function eaReduce(s: EaState, e: EaEvent): EaState {
  switch (e.t) {
    case 'ready':
      // Gönderim sürerken yeni kart gelmez; diğer durumlarda en son kart geçerlidir.
      if (s.k === 'approving' || s.k === 'submitting') return s;
      return { k: 'ready', frameId: e.frameId, hash: e.hash, summary: e.summary, url: e.url };
    case 'approve':
      return s.k === 'ready' ? { ...s, k: 'approving' } : s;
    case 'approved':
      return s.k === 'approving' ? { ...s, k: 'submitting', approvalId: e.approvalId, expiresAt: e.expiresAt } : s;
    case 'approve_failed':
      return s.k === 'approving' ? { k: 'refused', text: eaErrorText(e.status, e.detail, e.retryAfter), hash: s.hash } : s;
    case 'result':
      if (s.k !== 'submitting') return s;
      return e.ok
        ? { k: 'done', ok: true, text: 'Easy Apply başvurusu gönderildi ve kaydedildi.' }
        : { k: 'done', ok: false, text: REASON_TR[e.reason ?? ''] ?? (e.reason ? `Başvuru yapılmadı: ${e.reason}` : 'Başvuru yapılmadı.') };
    case 'page_changed':
      if (s.k === 'ready' || s.k === 'approving') return { k: 'invalid', text: INVALID_TEXT };
      return s;
    case 'cancel':
      return s.k === 'submitting' ? s : { k: 'idle' };
  }
}
