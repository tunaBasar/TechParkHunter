/**
 * Toplu başvuru uçları. Sözleşme: docs/agents/WORKER_RULES.md "Toplu başvuru (2026-12-10 08:55)".
 * Uç yoksa (404) ekran kartı/ilerlemeyi gizler; her yanıt Zod'dan geçer.
 */
import { z } from 'zod';
import { call } from '@/features/browser/api';

const idStr = z.union([z.string(), z.number()]).transform(String);
const s = z.string().nullable().optional().catch(null).transform((v) => v ?? null);

export const SuggestedItem = z
  .object({
    job_id: idStr,
    title: s,
    company: s,
    score: z.number().nullable().optional().catch(null).transform((v) => v ?? null),
    reason: s,
    apply_url: s,
    site: s,
  })
  .loose();
export type SuggestedItem = z.infer<typeof SuggestedItem>;

export const Suggested = z
  .object({
    items: z.array(SuggestedItem).catch([]),
    skipped: z.array(z.object({ job_id: idStr, reason: s }).loose()).catch([]),
  })
  .loose();
export type Suggested = z.infer<typeof Suggested>;

export const ITEM_STATES = ['queued', 'preparing', 'ready', 'filling', 'needs_user', 'submitted', 'skipped', 'failed', 'waiting_ai'] as const;
export type ItemState = (typeof ITEM_STATES)[number];

export const BatchItem = z
  .object({
    job_id: idStr,
    title: s,
    company: s,
    state: z.enum(ITEM_STATES).catch('queued'),
    reason: s,
    packet_status: s,
    updated_at: s,
    apply_url: s,
    site: s,
  })
  .loose();
export type BatchItem = z.infer<typeof BatchItem>;

export const Batch = z
  .object({
    id: idStr,
    created_at: s,
    status: z.enum(['running', 'paused', 'done', 'cancelled']).catch('running'),
    auto_submit: z.boolean().catch(false),
    expires_at: s,
    /** waiting_ai ya da durdurma mesajı (Türkçe, olduğu gibi gösterilir). */
    message: s,
    items: z.array(BatchItem).catch([]),
  })
  .loose();
export type Batch = z.infer<typeof Batch>;

/** `current`: parti yoksa null; açık yoksa son done/cancelled parti. Uç yoksa 404. */
const BatchOrNull = z.union([Batch, z.null()]).catch(null);

export const batchApi = {
  suggested: () => call('GET', '/apply/batch/suggested', Suggested),
  create: (job_ids: string[]) => call('POST', '/apply/batches', Batch, { job_ids }),
  current: () => call('GET', '/apply/batches/current', BatchOrNull),
  item: (id: string, jobId: string, state: ItemState, reason?: string) =>
    call('POST', `/apply/batches/${encodeURIComponent(id)}/items/${encodeURIComponent(jobId)}`, z.unknown(), reason ? { state, reason } : { state }),
  /** Yalnız ön yazı (zorunlu ön yazı alanı, "Ön yazı yaz"). Bitince paketi döner. */
  coverLetter: (jobId: string) => call('POST', `/jobs/${encodeURIComponent(jobId)}/packet/cover-letter`, z.unknown()),
  cancel: (id: string) => call('POST', `/apply/batches/${encodeURIComponent(id)}/cancel`, z.unknown()),
};
