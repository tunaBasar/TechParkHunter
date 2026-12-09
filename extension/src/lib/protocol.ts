/** Motor <-> host mesajları (Faz B protokolü). Hafif doğrulama: bozuk mesaj null döner. */
export type FieldInfo = { key: string; label: string; type: string; required: boolean; options?: string[] };
export type Filled = { key: string; label: string; source: string };
export type FileRes = { key: string; kind: "cv" | "cover_letter"; ok: boolean };
export type EaSummaryMsg = { company?: string | null; title?: string | null; steps: number; fields_filled: number; cv_file?: string | null };

export type EngineMsg =
  | { type: "hello"; frame: { url: string; top: boolean }; ats: string | null; form: unknown | null; open_links?: { text: string; href: string }[] }
  | { type: "fill_result"; filled: Filled[]; missing: FieldInfo[]; skipped: { key: string; label: string; reason: string }[]; files: FileRes[] }
  | { type: "questions"; items: FieldInfo[] }
  | { type: "step"; index: number; total?: number | null; final: boolean }
  | { type: "submit_observed"; url: string; ats: string | null; evidence: "submit_click" | "form_submit" | "success_text" | "url_change"; edited: { question: string; value: string }[] }
  | { type: "easy_apply_ready"; snapshot_hash: string; summary: EaSummaryMsg }
  | { type: "easy_apply_invalidated"; reason?: string }
  | { type: "easy_apply_result"; ok: boolean; reason?: string | null }
  | { type: "error"; message: string };

const str = (x: unknown, d = "") => (typeof x === "string" ? x : d);
const arr = (x: unknown): any[] => (Array.isArray(x) ? x : []);
const field = (f: any): FieldInfo | null =>
  f && typeof f.key === "string"
    ? { key: f.key, label: str(f.label), type: str(f.type, "text"), required: !!f.required, ...(Array.isArray(f.options) ? { options: f.options.filter((o: unknown) => typeof o === "string") } : {}) }
    : null;
const EVIDENCE = ["submit_click", "form_submit", "success_text", "url_change"];

export function parseEngineMsg(raw: unknown): EngineMsg | null {
  let m: any = raw;
  if (typeof raw === "string") { try { m = JSON.parse(raw); } catch { return null; } }
  if (!m || typeof m !== "object" || m.v !== 1 || typeof m.type !== "string") return null;
  switch (m.type) {
    case "hello":
      if (!m.frame || typeof m.frame.url !== "string") return null;
      return { type: "hello", frame: { url: m.frame.url, top: !!m.frame.top }, ats: typeof m.ats === "string" ? m.ats : null, form: m.form && typeof m.form === "object" ? m.form : null, open_links: Array.isArray(m.open_links) ? m.open_links.filter((l: any) => l && typeof l.href === "string").slice(0, 3).map((l: any) => ({ text: String(l.text || ""), href: l.href })) : undefined };
    case "fill_result":
      return {
        type: "fill_result",
        filled: arr(m.filled).filter((f) => f && typeof f.key === "string").map((f) => ({ key: f.key, label: str(f.label), source: str(f.source) })),
        missing: arr(m.missing).map(field).filter(Boolean) as FieldInfo[],
        skipped: arr(m.skipped).filter((f) => f && typeof f.key === "string").map((f) => ({ key: f.key, label: str(f.label), reason: str(f.reason, "unknown") })),
        files: arr(m.files).filter((f) => f && typeof f.key === "string" && (f.kind === "cv" || f.kind === "cover_letter")).map((f) => ({ key: f.key, kind: f.kind, ok: !!f.ok })),
      };
    case "questions":
      return { type: "questions", items: arr(m.items).map(field).filter(Boolean) as FieldInfo[] };
    case "step":
      return typeof m.index === "number" ? { type: "step", index: m.index, total: typeof m.total === "number" ? m.total : null, final: !!m.final } : null;
    case "submit_observed":
      if (typeof m.url !== "string" || !EVIDENCE.includes(m.evidence)) return null;
      return { type: "submit_observed", url: m.url, ats: typeof m.ats === "string" ? m.ats : null, evidence: m.evidence, edited: arr(m.edited).filter((e) => e && typeof e.question === "string" && typeof e.value === "string").map((e) => ({ question: e.question, value: e.value })) };
    case "easy_apply_ready": {
      if (typeof m.snapshot_hash !== "string" || !m.snapshot_hash) return null;
      const s = m.summary || {};
      return { type: "easy_apply_ready", snapshot_hash: m.snapshot_hash, summary: { company: typeof s.company === "string" ? s.company : null, title: typeof s.title === "string" ? s.title : null, steps: Number(s.steps) || 0, fields_filled: Number(s.fields_filled) || 0, cv_file: typeof s.cv_file === "string" ? s.cv_file : null } };
    }
    case "easy_apply_invalidated":
      return { type: "easy_apply_invalidated", reason: str(m.reason, "changed") };
    case "easy_apply_result":
      return typeof m.ok === "boolean" ? { type: "easy_apply_result", ok: m.ok, reason: typeof m.reason === "string" ? m.reason : null } : null;
    case "error":
      return { type: "error", message: str(m.message) };
  }
  return null;
}

export type FileBlob = { kind: "cv" | "cover_letter"; name: string; mime: string; base64: string };
export type Payload = {
  profile: Record<string, string>;
  packet: FillPacket | null;
  files: FileBlob[];
  saved_answers: { question: string; value: string }[];
  options: { easy_apply: boolean };
};
export type HostCmd =
  | ({ v: 1; type: "fill" } & Payload)
  | { v: 1; type: "answers"; items: { key: string; value: string | null }[] }
  | { v: 1; type: "easy_apply_submit"; approval_id: string; snapshot_hash: string; expires_at: string };

export type FillPacket = { id: number | string; status: string; lang: string | null; cover_letter: string | null; answers: { question: string; answer: string | null }[]; cv_url: string | null };
export type FillJob = { id: number | string; title: string | null; company: string | null; url: string | null; apply_url: string | null; source: string | null };
export type FillContext = {
  job: FillJob;
  packet: FillPacket | null;
  saved_answers: { id: number | string; question: string; value: string }[];
  easy_apply: { enabled: boolean; remaining_today: number | null; min_interval_sec: number | null };
};

/** Başvuran bilgileri: düz sözlük ya da {values: {...}}; iç içe bağlantılar `links.github` olur. */
export function flattenProfile(d: unknown): Record<string, string> {
  const src = (d && typeof d === "object" && "values" in (d as any) && (d as any).values && typeof (d as any).values === "object" ? (d as any).values : d) as Record<string, unknown>;
  const out: Record<string, string> = {};
  if (!src || typeof src !== "object") return out;
  for (const [k, v] of Object.entries(src)) {
    if (typeof v === "string") out[k] = v;
    else if (typeof v === "number" || typeof v === "boolean") out[k] = String(v);
    else if (v && typeof v === "object" && !Array.isArray(v)) for (const [k2, v2] of Object.entries(v as Record<string, unknown>)) if (typeof v2 === "string") out[`${k}.${k2}`] = v2;
  }
  return out;
}
