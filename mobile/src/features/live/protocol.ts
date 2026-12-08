/**
 * Canlı oturum WebSocket protokolü (backend/app/apply/routes.py live_ws +
 * backend/app/live/sessions.py handle_input):
 *  sunucu -> istemci: ikili JPEG kare (CDP screencast, en fazla 1280x900 CSS px),
 *                     metin {"type":"state","state","reason"}
 *  istemci -> sunucu: {"type":"tap","x","y"} (0-1), {"type":"scroll","dy"} (CSS px, +aşağı),
 *                     {"type":"text","value"} (<=5000), {"type":"key","key"}
 *  kapanış kodları: 4401 yetkisiz, 4404 oturum yok/kapalı.
 */
import { z } from 'zod';

/** Sunucunun tanıdığı tuşlar (backend/app/live/sessions.py KEYS). */
export const SERVER_KEYS = ['Enter', 'Tab', 'Backspace', 'Escape'] as const;
export const ARROW_KEYS = ['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight'] as const;
export const NAV_KEYS = ['Home', 'End', 'PageUp', 'PageDown'] as const;
export type LiveKey = (typeof SERVER_KEYS)[number] | (typeof ARROW_KEYS)[number] | (typeof NAV_KEYS)[number];
const ALL_KEYS = new Set<string>([...SERVER_KEYS, ...ARROW_KEYS, ...NAV_KEYS]);

/**
 * Masaüstü fiziksel klavye: KeyboardEvent -> sunucu mesajı. Yazdırılabilir tek karakter `text`,
 * tanınan tuşlar `key`; Ctrl/Cmd/Alt kombinasyonları (Ctrl+V yapıştırma dahil) tarayıcıya bırakılır (null).
 */
export function keyEventToMsg(e: { key: string; ctrlKey?: boolean; metaKey?: boolean; altKey?: boolean; isComposing?: boolean }): ClientMsg | null {
  if (e.isComposing || e.ctrlKey || e.metaKey || e.altKey) return null;
  if (ALL_KEYS.has(e.key)) return { type: 'key', key: e.key as LiveKey };
  if (e.key.length === 1 || [...e.key].length === 1) return { type: 'text', value: e.key };
  return null;
}

/** Fare tekerleği: piksel/satır/sayfa kipini piksele çevirir. */
export function wheelToDy(deltaY: number, deltaMode = 0): number {
  return deltaMode === 1 ? deltaY * 40 : deltaMode === 2 ? deltaY * 800 : deltaY;
}

export type ClientMsg =
  | { type: 'tap'; x: number; y: number }
  | { type: 'scroll'; dy: number }
  | { type: 'text'; value: string }
  | { type: 'key'; key: LiveKey };

const clamp = (v: number, a: number, b: number) => Math.min(b, Math.max(a, v));

/** Mesajı sunucunun kabul ettiği sınırlara çekip JSON'a çevirir; anlamsızsa null. */
export function encode(msg: ClientMsg): string | null {
  switch (msg.type) {
    case 'tap':
      if (!Number.isFinite(msg.x) || !Number.isFinite(msg.y)) return null;
      return JSON.stringify({ type: 'tap', x: clamp(msg.x, 0, 1), y: clamp(msg.y, 0, 1) });
    case 'scroll': {
      if (!Number.isFinite(msg.dy)) return null;
      const dy = Math.round(clamp(msg.dy, -3000, 3000));
      return dy === 0 ? null : JSON.stringify({ type: 'scroll', dy });
    }
    case 'text':
      return msg.value ? JSON.stringify({ type: 'text', value: msg.value.slice(0, 5000) }) : null;
    case 'key':
      return JSON.stringify({ type: 'key', key: msg.key });
  }
}

export const LiveStateMsg = z.object({ type: z.literal('state'), state: z.string(), reason: z.string().nullish() });
export type LiveState = { state: string; reason: string };

/** Metin çerçevesini çözer; tanınmazsa null. */
export function decodeText(raw: string): LiveState | null {
  try {
    const r = LiveStateMsg.safeParse(JSON.parse(raw));
    return r.success ? { state: r.data.state, reason: r.data.reason ?? '' } : null;
  } catch {
    return null;
  }
}

export const STATE_TEXT: Record<string, string> = {
  starting: 'Tarayıcı açılıyor',
  filling: 'Form dolduruluyor',
  ready: 'Form hazır',
  needs_user: 'Kontrol sende',
  waiting_user: 'Giriş bekleniyor',
  applied: 'Başvuru kaydedildi',
  closed: 'Oturum kapandı',
  error: 'Hata',
};
export const TERMINAL = new Set(['closed', 'error']);

/** Kapanış kodu -> yeniden denensin mi, kullanıcıya ne denecek. */
export function closeInfo(code: number): { retry: boolean; text: string } {
  if (code === 4401) return { retry: false, text: 'Giriş gerekli. Yeniden giriş yap.' };
  if (code === 4404) return { retry: false, text: 'Oturum bulunamadı ya da kapandı.' };
  if (code === 1000) return { retry: false, text: 'Oturum kapandı.' };
  return { retry: true, text: 'Bağlantı koptu, yeniden bağlanılıyor…' };
}

/** Üstel bekleme: 0.5 s, 1, 2, 4, 8, 15 s tavan (+%20 sarsıntı). */
export function backoffMs(attempt: number, rand: () => number = Math.random): number {
  const base = Math.min(15000, 500 * 2 ** Math.max(0, attempt));
  return Math.round(base * (0.9 + 0.2 * rand()));
}

/** Gizli TextInput'un nöbetçi tamponundan değişikliği çıkarır. */
export const SENTINEL = ' ';
export function diffInput(next: string): { backspaces: number; text: string } {
  if (next.startsWith(SENTINEL)) return { backspaces: 0, text: next.slice(SENTINEL.length) };
  // Nöbetçi silindi: Backspace. Kalan metin (olası IME yeniden yazımı) gönderilir.
  return { backspaces: 1, text: next };
}

/**
 * Gizli alanın önceki ve yeni metni arasındaki fark (ortak önek sonrası): silinen karakter
 * sayısı -> Backspace, eklenen metin -> text. Hızlı yazımda (her tuşta denetimli değeri
 * sıfırlamak yerine) önceki metne göre çalışır; tuş vuruşları birleşse de kaybolmaz/çoğalmaz.
 */
export function diffText(prev: string, next: string): { backspaces: number; text: string } {
  const a = [...prev];
  const b = [...next];
  let i = 0;
  while (i < a.length && i < b.length && a[i] === b[i]) i++;
  return { backspaces: a.length - i, text: b.slice(i).join('') };
}

const B64 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/';
/** ArrayBuffer -> base64 (kare başına ~100 KB; btoa+String.fromCharCode'dan hızlı ve yığın taşmasız). */
export function toBase64(buf: ArrayBuffer | Uint8Array): string {
  const b = buf instanceof Uint8Array ? buf : new Uint8Array(buf);
  const out: string[] = [];
  let chunk = '';
  let i = 0;
  for (; i + 2 < b.length; i += 3) {
    const n = (b[i] << 16) | (b[i + 1] << 8) | b[i + 2];
    chunk += B64[n >> 18] + B64[(n >> 12) & 63] + B64[(n >> 6) & 63] + B64[n & 63];
    if (chunk.length > 8192) {
      out.push(chunk);
      chunk = '';
    }
  }
  const rest = b.length - i;
  if (rest === 1) {
    const n = b[i] << 16;
    chunk += B64[n >> 18] + B64[(n >> 12) & 63] + '==';
  } else if (rest === 2) {
    const n = (b[i] << 16) | (b[i + 1] << 8);
    chunk += B64[n >> 18] + B64[(n >> 12) & 63] + B64[(n >> 6) & 63] + '=';
  }
  out.push(chunk);
  return out.join('');
}

/** JPEG başlığından (SOF) piksel boyutu; bulunamazsa null. */
export function jpegSize(buf: ArrayBuffer | Uint8Array): { width: number; height: number } | null {
  const b = buf instanceof Uint8Array ? buf : new Uint8Array(buf);
  if (b[0] !== 0xff || b[1] !== 0xd8) return null;
  let i = 2;
  while (i + 9 < b.length) {
    if (b[i] !== 0xff) return null;
    const m = b[i + 1];
    const len = (b[i + 2] << 8) | b[i + 3];
    if (m >= 0xc0 && m <= 0xcf && m !== 0xc4 && m !== 0xc8 && m !== 0xcc) {
      return { height: (b[i + 5] << 8) | b[i + 6], width: (b[i + 7] << 8) | b[i + 8] };
    }
    i += 2 + len;
  }
  return null;
}
