/**
 * Motor <-> host mesajları ve Faz B backend yanıtları (Zod). Sözleşme: docs/agents/WORKER_RULES.md "Motor protokolü".
 */
import { z } from 'zod';

const Opts = z.array(z.string()).optional();

export const FieldInfo = z
  .object({ key: z.string(), label: z.string().catch(''), type: z.string().catch('text'), required: z.boolean().catch(false), options: Opts })
  .loose();
export type FieldInfo = z.infer<typeof FieldInfo>;

const Base = { v: z.literal(1) };

export const HelloMsg = z.object({
  ...Base,
  type: z.literal('hello'),
  frame: z.object({ url: z.string(), top: z.boolean() }).loose(),
  ats: z.string().nullable().catch(null),
  form: z.object({ fields: z.unknown(), file_inputs: z.unknown() }).loose().nullable().catch(null),
  /** Form yoksa sayfadaki başvuru bağlantıları (en çok 3). Motor tıklamaz, kullanıcı seçer. */
  open_links: z
    .array(z.object({ text: z.string().catch(''), href: z.string() }).loose())
    .catch([])
    .transform((l) => l.filter((x) => /^https?:\/\//i.test(x.href)).slice(0, 3)),
});

export const FillResultMsg = z.object({
  ...Base,
  type: z.literal('fill_result'),
  filled: z.array(z.object({ key: z.string(), label: z.string().catch(''), source: z.string().catch('') }).loose()),
  missing: z.array(FieldInfo),
  skipped: z.array(z.object({ key: z.string(), label: z.string().catch(''), reason: z.string().catch('unknown') }).loose()).catch([]),
  files: z.array(z.object({ key: z.string(), kind: z.enum(['cv', 'cover_letter']), ok: z.boolean() }).loose()).catch([]),
  /** Toplu başvuru: form gönderilmeye hazır mı; değilse engeller ("Ülke", "KVKK onayı"). Eski motorda yok. */
  complete: z
    .object({
      ok: z.boolean(),
      /** Kısa Türkçe etiketler: "Ülke", "2 soru", "KVKK onayı", "Doğrulama", "Giriş", "CV dosyası". */
      blockers: z
        .array(z.string())
        .catch([])
        .transform((l) => l.map((x) => x.trim()).filter(Boolean)),
    })
    .loose()
    .optional()
    .catch(undefined),
});

export const QuestionsMsg = z.object({ ...Base, type: z.literal('questions'), items: z.array(FieldInfo) });

export const StepMsg = z.object({ ...Base, type: z.literal('step'), index: z.number(), total: z.number().nullable().optional(), final: z.boolean() });

export const SubmitObservedMsg = z.object({
  ...Base,
  type: z.literal('submit_observed'),
  url: z.string(),
  ats: z.string().nullable().catch(null),
  evidence: z.enum(['submit_click', 'form_submit', 'success_text', 'url_change']),
  edited: z.array(z.object({ question: z.string(), value: z.string() })).catch([]),
});

export const EasyApplyReadyMsg = z.object({
  ...Base,
  type: z.literal('easy_apply_ready'),
  snapshot_hash: z.string().min(1),
  summary: z
    .object({
      company: z.string().nullable().optional(),
      title: z.string().nullable().optional(),
      steps: z.number().catch(0),
      fields_filled: z.number().catch(0),
      cv_file: z.string().nullable().optional(),
    })
    .loose(),
});

export const EasyApplyResultMsg = z.object({ ...Base, type: z.literal('easy_apply_result'), ok: z.boolean(), reason: z.string().nullable().optional() });
export const BATCH_SUBMIT_REASONS = [
  'token', 'already_submitted', 'linkedin_easy_apply_only', 'no_batch', 'bad_request', 'batch_mismatch', 'auto_submit_off', 'expired',
  'changed', 'not_final_step', 'incomplete', 'not_ready', 'no_form', 'no_submit_button', 'ambiguous_submit', 'invalid_form',
] as const;
export type BatchSubmitReason = (typeof BATCH_SUBMIT_REASONS)[number];

/** Motorun toplu gönderim sonucu. Başarıda ardından submit_observed gelir; kayıt onunla yapılır. Bilinmeyen neden dizge kalır. */
export const BatchSubmitResultMsg = z.object({
  ...Base,
  type: z.literal('batch_submit_result'),
  ok: z.boolean(),
  reason: z.string().nullable().optional().catch(null),
});
export const ErrorMsg = z.object({ ...Base, type: z.literal('error'), message: z.string().catch('') });

/** Motorun easy_apply_ready'den sonra sayfada değişiklik gördüğünü bildirmesi (isteğe bağlı, kartı geçersiz kılar). */
export const EasyApplyInvalidatedMsg = z.object({ ...Base, type: z.literal('easy_apply_invalidated') }).loose();

/** Kullanıcının gerçek dokunuşu/tuşu (motor en çok 2 sn'de bir yollar). */
export const UserActiveMsg = z.object({ ...Base, type: z.literal('user_active') }).loose();

export const EngineMsg = z.discriminatedUnion('type', [
  UserActiveMsg,
  HelloMsg,
  FillResultMsg,
  QuestionsMsg,
  StepMsg,
  SubmitObservedMsg,
  EasyApplyReadyMsg,
  EasyApplyResultMsg,
  ErrorMsg,
  EasyApplyInvalidatedMsg,
  BatchSubmitResultMsg,
]);
export type EngineMsg = z.infer<typeof EngineMsg>;

/** Ham köprü verisini çözer; bilinmeyen/bozuk mesaj null (sessizce atlanır). */
export function parseEngineMsg(data: string): EngineMsg | null {
  let raw: unknown;
  try {
    raw = JSON.parse(data);
  } catch {
    return null;
  }
  const r = EngineMsg.safeParse(raw);
  return r.success ? r.data : null;
}

// ---- host -> motor ----

export type FileBlob = { kind: 'cv' | 'cover_letter'; name: string; mime: string; base64: string };
export type FillCmd = {
  v: 1;
  type: 'fill';
  profile: Record<string, string>;
  packet: FillPacket | null;
  files: FileBlob[];
  saved_answers: { question: string; value: string }[];
  options: { easy_apply: boolean; batch?: BatchFillOption };
};
/** Toplu başvuru bilgisi (fill-context.batch, olduğu gibi). token: öğe başına tek kullanımlık; yalnız fill-context verir. */
export type BatchFillOption = { id: string; auto_submit: boolean; expires_at: string | null; token: string | null };
export type BatchSubmitCmd = { v: 1; type: 'batch_submit'; batch_id: string; job_id: string; token: string };
export type AnswersCmd = { v: 1; type: 'answers'; items: { key: string; value: string | null }[] };
export type EasyApplySubmitCmd = { v: 1; type: 'easy_apply_submit'; approval_id: string; snapshot_hash: string; expires_at: string };
export type HostCmd = FillCmd | AnswersCmd | EasyApplySubmitCmd | BatchSubmitCmd;

export const encodeCmd = (c: HostCmd): string => JSON.stringify(c);

// ---- backend ----

export const FillPacket = z
  .object({
    id: z.union([z.number(), z.string()]),
    status: z.string().catch(''),
    lang: z.string().nullable().catch(null),
    cover_letter: z.string().nullable().catch(null),
    answers: z.array(z.object({ question: z.string(), answer: z.string().nullable().catch(null) }).loose()).catch([]),
    cv_url: z.string().nullable().catch(null),
  })
  .loose();
export type FillPacket = z.infer<typeof FillPacket>;

export const FillContext = z
  .object({
    job: z
      .object({
        id: z.union([z.number(), z.string()]),
        title: z.string().nullable().catch(null),
        company: z.string().nullable().catch(null),
        url: z.string().nullable().catch(null),
        apply_url: z.string().nullable().catch(null),
        source: z.string().nullable().catch(null),
      })
      .loose(),
    packet: FillPacket.nullable().catch(null),
    saved_answers: z.array(z.object({ id: z.union([z.number(), z.string()]), question: z.string(), value: z.string() }).loose()).catch([]),
    easy_apply: z
      .object({ enabled: z.boolean(), remaining_today: z.number().nullable().catch(null), min_interval_sec: z.number().nullable().catch(null) })
      .loose()
      .catch({ enabled: false, remaining_today: null, min_interval_sec: null }),
    /** İlan açık bir toplu başvuru partisindeyse. Eski sunucuda yok. */
    batch: z
      .object({
        id: z.union([z.string(), z.number()]).transform(String),
        auto_submit: z.boolean().catch(false),
        expires_at: z.string().nullable().catch(null),
        token: z.string().nullable().optional().catch(null),
      })
      .loose()
      .nullable()
      .optional()
      .catch(null),
  })
  .loose();
export type FillContext = z.infer<typeof FillContext>;

/** Başvuran bilgileri: düz sözlük ya da {values: {...}} biçimi kabul edilir, değerler dizgeye çevrilir. */
export const FillProfile = z
  .union([z.object({ values: z.record(z.string(), z.unknown()) }).loose(), z.record(z.string(), z.unknown())])
  .transform((d): Record<string, string> => {
    const src = (d && typeof d === 'object' && 'values' in d && d.values && typeof d.values === 'object' ? d.values : d) as Record<string, unknown>;
    const out: Record<string, string> = {};
    for (const [k, v] of Object.entries(src)) {
      if (typeof v === 'string') out[k] = v;
      else if (typeof v === 'number' || typeof v === 'boolean') out[k] = String(v);
      else if (v && typeof v === 'object' && !Array.isArray(v)) {
        // bağlantılar: {linkedin: "...", github: "..."}
        for (const [k2, v2] of Object.entries(v as Record<string, unknown>)) if (typeof v2 === 'string') out[`${k}.${k2}`] = v2;
      }
    }
    return out;
  });

export const AnswersResp = z.object({
  answers: z.array(z.object({ key: z.string(), value: z.string().nullable(), source: z.string().catch('none') }).loose()),
});

export const ObservedResp = z.object({ ok: z.boolean(), application_id: z.union([z.number(), z.string()]).nullable().catch(null), duplicate: z.boolean().catch(false) }).loose();
export const ApprovalResp = z.object({ approval_id: z.union([z.string(), z.number()]).transform(String), expires_at: z.string() }).loose();
export const OkResp = z.unknown();
