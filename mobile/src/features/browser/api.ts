/**
 * Faz B uçları. Kendi fetch'imiz: durum kodu ve gövde (429 retry_after) ekrana lazım; her yanıt Zod'dan geçer.
 * 404: backend henüz bu ucu sunmuyor, ekran paketsiz/profilsiz düşer.
 */
import type { z } from 'zod';
import { apiUrl, authHeaders, getSession, parseWith } from '@/api/client';
import { AnswersResp, ApprovalResp, FillContext, FillProfile, ObservedResp, OkResp, type FieldInfo } from './protocol';

export type Res<T> = { ok: true; data: T } | { ok: false; status: number; detail: string | null; retryAfter: number | null };

export async function call<S extends z.ZodType>(method: string, path: string, schema: S, body?: unknown): Promise<Res<z.output<S>>> {
  if (!getSession().server) return { ok: false, status: 0, detail: 'Sunucu adresi yok.', retryAfter: null };
  let res: Response;
  try {
    res = await fetch(apiUrl(path), {
      method,
      headers: { Accept: 'application/json', ...(body !== undefined ? { 'Content-Type': 'application/json' } : {}), ...authHeaders() },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    return { ok: false, status: 0, detail: null, retryAfter: null };
  }
  let data: unknown = null;
  try {
    const t = await res.text();
    data = t ? JSON.parse(t) : null;
  } catch {
    data = null;
  }
  if (!res.ok) {
    const d = data as { detail?: unknown; retry_after?: unknown } | null;
    const ra = Number(d?.retry_after ?? res.headers.get('Retry-After'));
    return { ok: false, status: res.status, detail: typeof d?.detail === 'string' ? d.detail : null, retryAfter: Number.isFinite(ra) && ra > 0 ? ra : null };
  }
  try {
    return { ok: true, data: parseWith(schema, data, `${method} ${path.split('?')[0]}`) };
  } catch (e) {
    return { ok: false, status: -1, detail: (e as Error).message, retryAfter: null };
  }
}

export const browserApi = {
  fillContext: (jobId: string) => call('GET', `/jobs/${encodeURIComponent(jobId)}/fill-context`, FillContext),
  profile: () => call('GET', '/fill/profile', FillProfile),
  answers: (body: { job_id?: string; url: string; lang?: 'tr' | 'en'; questions: FieldInfo[] }) => call('POST', '/fill/answers', AnswersResp, body),
  saveAnswers: (items: { question: string; value: string }[]) => call('POST', '/fill/saved-answers', OkResp, { items }),
  observed: (body: { job_id?: string; url: string; company?: string; title?: string; ats?: string; evidence: string; via: 'in_app' | 'easy_apply' }) =>
    call('POST', '/applications/observed', ObservedResp, body),
  approve: (body: { job_id?: string; url: string; company?: string; title?: string; snapshot_hash: string }) =>
    call('POST', '/easy-apply/approvals', ApprovalResp, body),
  approvalResult: (id: string, body: { snapshot_hash: string; ok: boolean; reason?: string }) =>
    call('POST', `/easy-apply/approvals/${encodeURIComponent(id)}/result`, OkResp, body),
};

const B64 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/';

export function bytesToBase64(b: Uint8Array): string {
  let out = '';
  let i = 0;
  for (; i + 2 < b.length; i += 3) {
    const n = (b[i] << 16) | (b[i + 1] << 8) | b[i + 2];
    out += B64[(n >> 18) & 63] + B64[(n >> 12) & 63] + B64[(n >> 6) & 63] + B64[n & 63];
  }
  const rest = b.length - i;
  if (rest === 1) {
    const n = b[i] << 16;
    out += B64[(n >> 18) & 63] + B64[(n >> 12) & 63] + '==';
  } else if (rest === 2) {
    const n = (b[i] << 16) | (b[i + 1] << 8);
    out += B64[(n >> 18) & 63] + B64[(n >> 12) & 63] + B64[(n >> 6) & 63] + '=';
  }
  return out;
}

/** CV PDF'ini yetkili istekle indirir (cv_url "/api/..." ya da tam adres). 8 MB üstü atlanır. */
export async function downloadCv(cvUrl: string): Promise<string | null> {
  const s = getSession();
  const url = /^https?:\/\//i.test(cvUrl) ? cvUrl : `${s.server}${cvUrl.startsWith('/') ? '' : '/'}${cvUrl}`;
  try {
    const res = await fetch(url, { headers: authHeaders() });
    if (!res.ok) return null;
    const buf = new Uint8Array(await res.arrayBuffer());
    if (!buf.length || buf.length > 8 * 1024 * 1024) return null;
    return bytesToBase64(buf);
  } catch {
    return null;
  }
}

/** Dosya adı: "Ad_Soyad_CV.pdf" (Türkçe karakterler sadeleştirilir). */
export function cvFileName(profile: Record<string, string>): string {
  const name = profile.full_name || [profile.first_name, profile.last_name].filter(Boolean).join(' ') || 'CV';
  const tr: Record<string, string> = { ç: 'c', Ç: 'C', ğ: 'g', Ğ: 'G', ı: 'i', İ: 'I', ö: 'o', Ö: 'O', ş: 's', Ş: 'S', ü: 'u', Ü: 'U' };
  const clean = name.replace(/[çÇğĞıİöÖşŞüÜ]/g, (c) => tr[c] ?? c).replace(/[^A-Za-z0-9]+/g, '_').replace(/^_+|_+$/g, '');
  return `${clean || 'CV'}${clean.endsWith('CV') ? '' : '_CV'}.pdf`;
}
