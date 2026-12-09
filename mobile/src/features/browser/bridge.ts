/**
 * Köprü yönlendirmesi (saf, birim testli): hangi çerçeve form buldu, hangisine `fill` gitti,
 * çerçeve başına doldurma sonucu ve toplamlar. Çerçeve kimliği yerel modülden gelir (frameId).
 */
import type { EngineMsg, FieldInfo } from './protocol';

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
  | { kind: 'error'; frameId: string; message: string };

function blank(m: Meta): FrameState {
  return { frameId: m.frameId, isMainFrame: m.isMainFrame, origin: m.sourceOrigin, url: '', ats: null, hasForm: false, fillSent: false, filled: [], missing: [], files: [], finalStep: false, seen: false, openLinks: [] };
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
      f = { ...prev, hasForm: true, fillSent: true, filled: msg.filled, missing: msg.missing, files: msg.files };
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
  for (const [id, f] of Object.entries(frames)) out[id] = f.hasForm ? { ...f, fillSent: false } : f;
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
  /** Form yoksa önerilen başvuru bağlantıları, tekilleştirilmiş. */
  openLinks: { text: string; href: string }[];
};

export function totals(frames: Frames): Totals {
  const t: Totals = { frames: 0, filled: 0, missing: 0, missingItems: [], filesOk: 0, filesFailed: 0, finalStep: false, seen: 0, openLinks: [] };
  for (const f of Object.values(frames)) {
    if (f.seen) t.seen += 1;
    for (const l of f.openLinks ?? []) if (t.openLinks.length < 3 && !t.openLinks.some((x) => x.href === l.href)) t.openLinks.push(l);
    if (!f.hasForm) continue;
    t.frames += 1;
    t.filled += f.filled.length;
    t.missing += f.missing.length;
    for (const m of f.missing) t.missingItems.push({ ...m, frameId: f.frameId });
    for (const x of f.files) x.ok ? (t.filesOk += 1) : (t.filesFailed += 1);
    t.finalStep = t.finalStep || f.finalStep;
  }
  return t;
}
