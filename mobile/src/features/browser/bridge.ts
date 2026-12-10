/**
 * Köprü yönlendirmesi (saf, birim testli): hangi çerçeve form buldu, hangisine `fill` gitti,
 * çerçeve başına doldurma sonucu ve toplamlar. Çerçeve kimliği yerel modülden gelir (frameId).
 */
import type { BatchFillOption, BatchSubmitCmd, EngineMsg, FieldInfo, FileBlob, FillContext } from './protocol';

export type FrameState = {
  frameId: string;
  isMainFrame: boolean;
  origin: string;
  url: string;
  ats: string | null;
  hasForm: boolean;
  fillSent: boolean;
  filled: { key: string; label: string; source: string }[];
  missing: FieldInfo[];
  files: { key: string; kind: 'cv' | 'cover_letter'; ok: boolean }[];
  finalStep: boolean;
  seen: boolean;
  openLinks: { text: string; href: string }[];
  /** `fill` gönderildikten sonra fill_result geldi mi. */
  resulted: boolean;
};

export type Frames = Record<string, FrameState>;

export type Meta = { frameId: string; isMainFrame: boolean; sourceOrigin: string };

export type RouteAction =
  | { kind: 'send_fill'; frameId: string }
  | { kind: 'ask_answers'; frameId: string; items: FieldInfo[] }
  | { kind: 'submit_observed'; frameId: string; msg: Extract<EngineMsg, { type: 'submit_observed' }> }
  | { kind: 'easy_apply_ready'; frameId: string; msg: Extract<EngineMsg, { type: 'easy_apply_ready' }> }
  | { kind: 'easy_apply_result'; frameId: string; ok: boolean; reason: string | null }
  | { kind: 'easy_apply_invalidated'; frameId: string }
  | { kind: 'fill_complete'; frameId: string; ok: boolean; blockers: string[] }
  | { kind: 'batch_submit_result'; frameId: string; ok: boolean; reason: string | null }
  | { kind: 'error'; frameId: string; message: string };

function blank(m: Meta): FrameState {
  return { frameId: m.frameId, isMainFrame: m.isMainFrame, origin: m.sourceOrigin, url: '', ats: null, hasForm: false, fillSent: false, filled: [], missing: [], files: [], finalStep: false, seen: false, openLinks: [], resulted: false };
}

/**
 * Bir motor mesajını işler: yeni çerçeve durumu ve host'un yapacağı işler.
 * `canFill`: doldurma yükü hazır mı (profil yüklendi). Hazır değilse `fill` sonra `pendingFills` ile gönderilir.
 */
export function route(frames: Frames, meta: Meta, msg: EngineMsg, canFill: boolean): { frames: Frames; actions: RouteAction[] } {
  const prev = frames[meta.frameId] ?? blank(meta);
  let f: FrameState = prev;
  const actions: RouteAction[] = [];
  switch (msg.type) {
    case 'hello': {
      f = { ...prev, url: msg.frame.url, ats: msg.ats, hasForm: prev.hasForm || msg.form !== null, seen: true, openLinks: msg.open_links ?? [] };
      if (f.hasForm && !f.fillSent && canFill) {
        f = { ...f, fillSent: true };
        actions.push({ kind: 'send_fill', frameId: meta.frameId });
      }
      break;
    }
    case 'fill_result':
      f = { ...prev, hasForm: true, fillSent: true, resulted: true, filled: msg.filled, missing: msg.missing, files: msg.files };
      if (msg.complete) actions.push({ kind: 'fill_complete', frameId: meta.frameId, ok: msg.complete.ok, blockers: msg.complete.blockers });
      break;
    case 'batch_submit_result':
      actions.push({ kind: 'batch_submit_result', frameId: meta.frameId, ok: msg.ok, reason: msg.reason ?? null });
      break;
    case 'questions':
      if (msg.items.length) actions.push({ kind: 'ask_answers', frameId: meta.frameId, items: msg.items.slice(0, 30) });
      break;
    case 'step':
      f = { ...prev, finalStep: msg.final };
      break;
    case 'submit_observed':
      actions.push({ kind: 'submit_observed', frameId: meta.frameId, msg });
      break;
    case 'easy_apply_ready':
      actions.push({ kind: 'easy_apply_ready', frameId: meta.frameId, msg });
      break;
    case 'easy_apply_result':
      actions.push({ kind: 'easy_apply_result', frameId: meta.frameId, ok: msg.ok, reason: msg.reason ?? null });
      break;
    case 'easy_apply_invalidated':
      actions.push({ kind: 'easy_apply_invalidated', frameId: meta.frameId });
      break;
    case 'error':
      actions.push({ kind: 'error', frameId: meta.frameId, message: msg.message });
      break;
  }
  return { frames: f === prev && frames[meta.frameId] ? frames : { ...frames, [meta.frameId]: f }, actions };
}

/** Yük hazır olunca, formu olup henüz `fill` almamış çerçeveler. */
export function pendingFills(frames: Frames): string[] {
  return Object.values(frames).filter((f) => f.hasForm && !f.fillSent).map((f) => f.frameId);
}

/** Yeni yük (ör. CV hazırlandı) geldiğinde formlu çerçevelere `fill` yeniden gönderilsin. */
export function resetFills(frames: Frames): Frames {
  const out: Frames = {};
  for (const [id, f] of Object.entries(frames)) out[id] = f.hasForm ? { ...f, fillSent: false, resulted: false } : f;
  return out;
}

export function markFillSent(frames: Frames, ids: string[]): Frames {
  const out = { ...frames };
  for (const id of ids) if (out[id]) out[id] = { ...out[id], fillSent: true };
  return out;
}

export type Totals = {
  frames: number;
  filled: number;
  missing: number;
  missingItems: (FieldInfo & { frameId: string })[];
  filesOk: number;
  filesFailed: number;
  finalStep: boolean;
  /** Motorun yüklendiği çerçeve sayısı; formu olmasa da. */
  seen: number;
  /** `fill` gitmiş ya da bekleyen ama sonucu gelmemiş formlu çerçeve sayısı. */
  filling: number;
  /** Form yoksa önerilen başvuru bağlantıları, tekilleştirilmiş. */
  openLinks: { text: string; href: string }[];
};

export function totals(frames: Frames): Totals {
  const t: Totals = { filling: 0, frames: 0, filled: 0, missing: 0, missingItems: [], filesOk: 0, filesFailed: 0, finalStep: false, seen: 0, openLinks: [] };
  for (const f of Object.values(frames)) {
    if (f.seen) t.seen += 1;
    for (const l of f.openLinks ?? []) if (t.openLinks.length < 3 && !t.openLinks.some((x) => x.href === l.href)) t.openLinks.push(l);
    if (!f.hasForm) continue;
    t.frames += 1;
    if (!f.resulted) t.filling += 1;
    t.filled += f.filled.length;
    t.missing += f.missing.length;
    for (const m of f.missing) t.missingItems.push({ ...m, frameId: f.frameId });
    for (const x of f.files) x.ok ? (t.filesOk += 1) : (t.filesFailed += 1);
    t.finalStep = t.finalStep || f.finalStep;
  }
  return t;
}

// --- klavye: yalnız uygulamanın `fill` isteğinden sonraki ilk fill_result kapatır ------------------

/** Klavye kapatma bekleyen çerçeveler. Kullanıcı dokununca (user_active) hepsi düşer. */
export type KbArm = ReadonlySet<string>;

export type KbEvent = { t: 'fill_sent'; frameId: string } | { t: 'msg'; frameId: string; type: string };

export function kbStep(armed: KbArm, e: KbEvent): { armed: KbArm; dismiss: boolean } {
  if (e.t === 'fill_sent') return { armed: new Set(armed).add(e.frameId), dismiss: false };
  if (e.type === 'user_active') return { armed: new Set(), dismiss: false };
  if (e.type === 'fill_result' && armed.has(e.frameId)) {
    const next = new Set(armed);
    next.delete(e.frameId);
    return { armed: next, dismiss: true };
  }
  return { armed, dismiss: false };
}

// --- durum çubuğu ----------------------------------------------------------------------------

export type StatusIn = {
  totals: Totals;
  noForm: boolean;
  /** Sunucudan cevabı beklenen soru sayısı. */
  asking: number;
  packetWait: 'idle' | 'waiting' | 'ready' | 'failed';
  ai: string;
  error: string | null;
  loading: boolean;
};

export type Status = { text: string; busy: boolean; tone: 'neutral' | 'ok' | 'warn' | 'err' };

const counts = (t: Totals) => `${t.filled} doldu · ${t.missing} eksik`;

export function statusLine(s: StatusIn): Status {
  const t = s.totals;
  if (s.error) return { text: s.error.length > 60 ? `${s.error.slice(0, 57)}...` : s.error, busy: false, tone: 'err' };
  if (t.frames === 0) {
    if (s.noForm) return { text: s.packetWait === 'waiting' ? 'Form yok · CV hazırlanıyor' : 'Form yok', busy: s.packetWait === 'waiting', tone: 'neutral' };
    return { text: s.packetWait === 'waiting' ? 'Form aranıyor · CV hazırlanıyor' : 'Form aranıyor', busy: true, tone: 'neutral' };
  }
  if (s.asking > 0) return { text: `${s.ai} ${s.asking} soruyu yanıtlıyor`, busy: true, tone: 'neutral' };
  if (t.filling > 0) return { text: 'Dolduruluyor', busy: true, tone: 'neutral' };
  if (s.packetWait === 'waiting') return { text: `CV hazırlanıyor · ${counts(t)}`, busy: true, tone: 'neutral' };
  return { text: counts(t), busy: false, tone: t.missing ? 'warn' : 'ok' };
}

// --- toplu başvuru ---------------------------------------------------------------------------

/** fill options'a giden parti bilgisi: fill-context.batch olduğu gibi; yoksa hiç (manuel kip). */
export function batchOption(ctx: Pick<FillContext, 'batch'> | null): { batch?: BatchFillOption } {
  const b = ctx?.batch;
  if (!b) return {};
  return { batch: { ...b, id: b.id, auto_submit: b.auto_submit, expires_at: b.expires_at, token: b.token ?? null } };
}

const B64 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/';

/** UTF-8 metin -> base64 (Hermes'te Buffer yok). */
export function utf8Base64(text: string): string {
  const bytes: number[] = [];
  for (const ch of text) {
    let c = ch.codePointAt(0) as number;
    if (c < 0x80) bytes.push(c);
    else if (c < 0x800) bytes.push(0xc0 | (c >> 6), 0x80 | (c & 63));
    else if (c < 0x10000) bytes.push(0xe0 | (c >> 12), 0x80 | ((c >> 6) & 63), 0x80 | (c & 63));
    else bytes.push(0xf0 | (c >> 18), 0x80 | ((c >> 12) & 63), 0x80 | ((c >> 6) & 63), 0x80 | (c & 63));
  }
  let out = '';
  for (let i = 0; i < bytes.length; i += 3) {
    const [a, b = 0, c = 0] = [bytes[i], bytes[i + 1], bytes[i + 2]];
    const n = (a << 16) | (b << 8) | c;
    out += B64[(n >> 18) & 63] + B64[(n >> 12) & 63] + (i + 1 < bytes.length ? B64[(n >> 6) & 63] : '=') + (i + 2 < bytes.length ? B64[n & 63] : '=');
  }
  return out;
}

/** Paketteki ön yazı metni -> zorunlu ön yazı dosya alanı için düz metin dosyası. Metin yoksa null. */
export function coverLetterFile(text: string | null | undefined, cvName: string): FileBlob | null {
  const t = (text ?? '').trim();
  if (!t) return null;
  const base = cvName.replace(/\.pdf$/i, '').replace(/_?CV$/i, '') || 'On_Yazi';
  return { kind: 'cover_letter', name: `${base}_On_Yazi.txt`.replace(/^_/, ''), mime: 'text/plain', base64: utf8Base64(t) };
}

/** Form tamamsa motora gidecek batch_submit; fill-context.batch yoksa, otomatik kapalıysa ya da token yoksa null. */
export function batchSubmitCmd(ctx: Pick<FillContext, 'batch'> | null, jobId: string | undefined, ok: boolean): BatchSubmitCmd | null {
  const b = ctx?.batch;
  if (!ok || !jobId || !b || !b.auto_submit || !b.token) return null;
  return { v: 1, type: 'batch_submit', batch_id: b.id, job_id: jobId, token: b.token };
}
