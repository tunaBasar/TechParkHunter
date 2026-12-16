/**
 * Yerel istemci: yalnız loopback adresi chrome.storage.local'da. Her çağrı durum kodunu korur (429 retry_after vb.).
 * 404: sunucu bu ucu henüz sunmuyor, çağıran düzgün düşer.
 */
import { DEFAULT_SERVER, localServer } from "./domains";
import { flattenProfile, type FieldInfo, type FillContext } from "./protocol";

export type Session = { server: string };
export type Res<T> = { ok: true; data: T } | { ok: false; status: number; detail: string | null; retryAfter: number | null };

const KEY = "tph_session";

export async function getSession(): Promise<Session> {
  const r = await chrome.storage.local.get(KEY);
  const s = (r[KEY] ?? {}) as Partial<Session>;
  let server = DEFAULT_SERVER;
  try { server = localServer(s.server || DEFAULT_SERVER); } catch { /* Eski uzak adresi kullanma. */ }
  const clean = { server };
  if (JSON.stringify(s) !== JSON.stringify(clean)) await chrome.storage.local.set({ [KEY]: clean });
  return clean;
}
export async function setSession(s: Partial<Session>) {
  const server = localServer(s.server ?? (await getSession()).server);
  await chrome.storage.local.set({ [KEY]: { server } });
}
export const normServer = localServer;

export async function call<T = any>(method: string, path: string, body?: unknown, sess?: Session): Promise<Res<T>> {
  const s = sess ?? (await getSession());
  let res: Response;
  try {
    const server = localServer(s.server);
    if (!path.startsWith("/") || path.startsWith("//")) throw new Error("Geçersiz yol");
    res = await fetch(`${server}/api${path}`, {
      redirect: "error",
      credentials: "omit",
      method,
      headers: {
        Accept: "application/json",
        ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    return { ok: false, status: 0, detail: null, retryAfter: null };
  }
  let data: any = null;
  try { const t = await res.text(); data = t ? JSON.parse(t) : null; } catch { data = null; }
  if (!res.ok) {
    const ra = Number(data?.retry_after ?? res.headers.get("Retry-After"));
    return { ok: false, status: res.status, detail: typeof data?.detail === "string" ? data.detail : null, retryAfter: Number.isFinite(ra) && ra > 0 ? ra : null };
  }
  return { ok: true, data: data as T };
}

export type JobSummary = {
  id: string; title: string; company: string; location: string; url: string; apply_url: string; source: string;
  status: string; ats_score: number | null; ai_eval: { score?: number; decision?: string; reason?: string; reasons?: string[] } | null;
  description: string; ats?: { score?: number } | null;
};
export const jobScore = (j: JobSummary): number | null =>
  typeof j.ai_eval?.score === "number" ? j.ai_eval.score : typeof j.ats?.score === "number" ? j.ats.score : j.ats_score ?? null;

export const api = {
  jobs: (q = "") => call<{ jobs: JobSummary[]; total: number }>("GET", `/jobs/?limit=60&hide_knocked_out=true${q}`),
  job: (id: string) => call<JobSummary>("GET", `/jobs/${encodeURIComponent(id)}`),
  lookup: (url: string) => call<{ job_id: string | null }>("GET", `/jobs/lookup?url=${encodeURIComponent(url)}`),
  saveUrl: (url: string, title?: string) => call<{ job_id: string; created: boolean }>("POST", "/jobs/save-url", { url, ...(title ? { title } : {}) }),
  fillContext: (jobId: string) => call<FillContext>("GET", `/jobs/${encodeURIComponent(jobId)}/fill-context`),
  profile: async (): Promise<Res<Record<string, string>>> => {
    const r = await call("GET", "/fill/profile");
    return r.ok ? { ok: true, data: flattenProfile(r.data) } : r;
  },
  answers: (body: { job_id?: string; url: string; lang?: string; questions: FieldInfo[] }) =>
    call<{ answers: { key: string; value: string | null; source: string }[] }>("POST", "/fill/answers", body),
  savedAnswers: () => call<{ items?: { id: number | string; question: string; value: string }[] } | { id: number | string; question: string; value: string }[]>("GET", "/fill/saved-answers"),
  saveAnswers: (items: { question: string; value: string }[]) => call("POST", "/fill/saved-answers", { items }),
  patchAnswer: (id: string | number, value: string) => call("PATCH", `/fill/saved-answers/${id}`, { value }),
  deleteAnswer: (id: string | number) => call("DELETE", `/fill/saved-answers/${id}`),
  observed: (body: { job_id?: string; url: string; company?: string; title?: string; ats?: string; evidence: string; via: "in_app" }) =>
    call<{ ok: boolean; application_id: unknown; duplicate: boolean }>("POST", "/applications/observed", body),
};

export function savedList(d: any): { id: number | string; question: string; value: string }[] {
  const a = Array.isArray(d) ? d : Array.isArray(d?.items) ? d.items : Array.isArray(d?.answers) ? d.answers : [];
  return a.filter((x: any) => x && typeof x.question === "string");
}

const B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
export function bytesToBase64(b: Uint8Array): string {
  let out = "";
  let i = 0;
  for (; i + 2 < b.length; i += 3) {
    const n = (b[i] << 16) | (b[i + 1] << 8) | b[i + 2];
    out += B64[(n >> 18) & 63] + B64[(n >> 12) & 63] + B64[(n >> 6) & 63] + B64[n & 63];
  }
  const rest = b.length - i;
  if (rest === 1) { const n = b[i] << 16; out += B64[(n >> 18) & 63] + B64[(n >> 12) & 63] + "=="; }
  else if (rest === 2) { const n = (b[i] << 16) | (b[i + 1] << 8); out += B64[(n >> 18) & 63] + B64[(n >> 12) & 63] + B64[(n >> 6) & 63] + "="; }
  return out;
}

export async function downloadCv(cvUrl: string): Promise<string | null> {
  const s = await getSession();
  try {
    const origin = localServer(s.server);
    const url = new URL(cvUrl, `${origin}/`);
    if (url.origin !== origin || url.username || url.password) return null;
    const res = await fetch(url.href, { redirect: "error", credentials: "omit" });
    if (!res.ok) return null;
    const buf = new Uint8Array(await res.arrayBuffer());
    if (!buf.length || buf.length > 8 * 1024 * 1024) return null;
    return bytesToBase64(buf);
  } catch { return null; }
}

export function cvFileName(profile: Record<string, string>): string {
  const name = profile.full_name || [profile.first_name, profile.last_name].filter(Boolean).join(" ") || "CV";
  const tr: Record<string, string> = { ç: "c", Ç: "C", ğ: "g", Ğ: "G", ı: "i", İ: "I", ö: "o", Ö: "O", ş: "s", Ş: "S", ü: "u", Ü: "U" };
  const clean = name.replace(/[çÇğĞıİöÖşŞüÜ]/g, (c) => tr[c] ?? c).replace(/[^A-Za-z0-9]+/g, "_").replace(/^_+|_+$/g, "");
  return `${clean || "CV"}${clean.endsWith("CV") ? "" : "_CV"}.pdf`;
}
