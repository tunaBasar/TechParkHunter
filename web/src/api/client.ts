import type { z } from 'zod';

/**
 * Tek HTTP istemcisi. Sunucu adresi ve token AuthProvider tarafından `configure` ile verilir.
 * Her JSON yanıt Zod şemasıyla doğrulanır; biçim uymazsa ApiError(kind: 'schema') atılır
 * ve console.error ile "[zod]" önekiyle günlüğe yazılır (duman testi bunu hata sayar).
 */
export class ApiError extends Error {
  status: number;
  kind: 'http' | 'network' | 'schema';
  constructor(message: string, status: number, kind: ApiError['kind'] = 'http') {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.kind = kind;
  }
}

type Session = { server: string; token: string | null };
const session: Session = { server: '', token: null };
let unauthorized: (() => void) | null = null;

export function configure(next: Partial<Session>) {
  Object.assign(session, next);
}
export const getSession = (): Readonly<Session> => session;
export function onUnauthorized(fn: (() => void) | null) {
  unauthorized = fn;
}

export const apiUrl = (path: string, server = session.server) => `${server}/api${path}`;


export function qs(params?: Record<string, string | number | boolean | null | undefined>): string {
  const parts: string[] = [];
  Object.entries(params ?? {}).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== '') parts.push(`${encodeURIComponent(k)}=${encodeURIComponent(String(v))}`);
  });
  return parts.length ? `?${parts.join('&')}` : '';
}

export type RequestOptions = {
  body?: unknown;
  form?: FormData;
  auth?: boolean;
  server?: string;
  signal?: AbortSignal;
  /** Varsayılan zaman aşımını değiştirir (ms). */
  timeoutMs?: number;
};

export const authHeaders = (): Record<string, string> =>
  session.token ? { Authorization: `Bearer ${session.token}` } : {};

export const GET_TIMEOUT_MS = 30_000;
export const WRITE_TIMEOUT_MS = 120_000;
export const NETWORK_ERROR = 'Sunucuya ulaşılamadı. İnternet bağlantını ve sunucu adresini kontrol et.';

async function raw(method: string, path: string, opts: RequestOptions = {}): Promise<Response> {
  const { body, form, auth = true, server, signal, timeoutMs } = opts;
  const base = server ?? session.server;
  if (!base) throw new ApiError('Sunucu adresi tanımlı değil.', 0, 'network');
  const headers: Record<string, string> = { Accept: 'application/json' };
  if (auth) Object.assign(headers, authHeaders());
  if (body !== undefined && !form) headers['Content-Type'] = 'application/json';
  let res: Response;
  // Varsayılan zaman aşımı: GET 30 sn, diğerleri 120 sn. AbortController isteği keser; bazı Android
  // ağ yığınlarında abort fetch'i sonlandırmadığı için Promise.race ile kesin sınır da konur.
  const ms = timeoutMs ?? (method === 'GET' ? GET_TIMEOUT_MS : WRITE_TIMEOUT_MS);
  const ctl = signal ? null : new AbortController();
  let timer: ReturnType<typeof setTimeout> | null = null;
  const deadline = new Promise<never>((_, reject) => {
    timer = setTimeout(() => {
      ctl?.abort();
      reject(new ApiError(NETWORK_ERROR, 0, 'network'));
    }, ms);
  });
  try {
    res = await Promise.race([
      fetch(apiUrl(path, base), {
        method,
        headers,
        body: form ?? (body === undefined ? undefined : JSON.stringify(body)),
        signal: signal ?? ctl?.signal,
      }),
      deadline,
    ]);
  } catch {
    throw new ApiError(NETWORK_ERROR, 0, 'network');
  } finally {
    if (timer) clearTimeout(timer);
  }
  if (res.status === 401 && auth) {
    session.token = null;
    unauthorized?.();
  }
  if (!res.ok) {
    let detail: string | null = null;
    try {
      const d = await res.json();
      if (typeof d?.detail === 'string') detail = d.detail;
      else if (Array.isArray(d?.detail) && d.detail[0]?.msg) detail = String(d.detail[0].msg);
    } catch {
      // gövde JSON değil
    }
    if (res.status === 403) detail = 'Bu işlem için yetkin yok.';
    throw new ApiError(detail ?? `İstek başarısız (${res.status}).`, res.status);
  }
  return res;
}

export function parseWith<S extends z.ZodType>(schema: S, data: unknown, where: string): z.output<S> {
  const r = schema.safeParse(data);
  if (!r.success) {
    const issue = r.error.issues[0];
    const msg = `${where}: ${issue?.path.join('.') || '(kök)'} ${issue?.message ?? ''}`;
    console.error(`[zod] ${msg}`);
    throw new ApiError(`Sunucu yanıtı beklenen biçimde değil (${msg}).`, -1, 'schema');
  }
  return r.data;
}

export async function request<S extends z.ZodType>(
  method: string,
  path: string,
  schema: S,
  opts: RequestOptions = {},
): Promise<z.output<S>> {
  const res = await raw(method, path, opts);
  const text = await res.text();
  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      throw new ApiError('Sunucu JSON olmayan bir yanıt döndü.', res.status, 'schema');
    }
  }
  return parseWith(schema, data, `${method} ${path.split('?')[0]}`);
}

/** İkili içerik (PDF, zip). */
export async function requestBlob(path: string, opts: RequestOptions = {}): Promise<Blob> {
  const res = await raw('GET', path, opts);
  return res.blob();
}
