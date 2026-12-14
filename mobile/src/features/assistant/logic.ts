/** Asistan balonu: saf hesaplar (test edilebilir, platformdan bağımsız). */

export const BUBBLE_SIZE = 52;
export const TAP_SLOP = 6;
export const EDGE_GAP = 12;
/** Alt sekme çubuğunun yüksekliği, güvenli alan hariç. */
export const TAB_BAR_H = 64;

export type Side = 'left' | 'right';
export type BubblePos = { side: Side; y: number };
export type Bounds = { minX: number; maxX: number; minY: number; maxY: number };
export type Insets = { top: number; bottom: number; left: number; right: number };

/** Balonun girebileceği alan: güvenli alan ve sekme çubuğu dışarıda kalır. */
export function bubbleBounds(width: number, height: number, insets: Insets, tabBar: boolean): Bounds {
  const bottom = insets.bottom + (tabBar ? TAB_BAR_H : 0) + EDGE_GAP;
  const minY = insets.top + EDGE_GAP;
  return {
    minX: insets.left + EDGE_GAP,
    maxX: Math.max(insets.left + EDGE_GAP, width - insets.right - EDGE_GAP - BUBBLE_SIZE),
    minY,
    maxY: Math.max(minY, height - bottom - BUBBLE_SIZE),
  };
}

export const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));

/** Hareket eşiğin altındaysa dokunmadır. */
export const isTap = (dx: number, dy: number) => Math.hypot(dx, dy) < TAP_SLOP;

/** Bırakılan noktayı en yakın yan kenara yapıştırır. */
export function snap(x: number, y: number, b: Bounds): BubblePos {
  const mid = (b.minX + b.maxX) / 2;
  return { side: x < mid ? 'left' : 'right', y: clamp(y, b.minY, b.maxY) };
}

/** Kayıtlı konumu ekrana çevirir; ekran değiştiyse içeri çeker. */
export function toXY(p: BubblePos, b: Bounds): { x: number; y: number } {
  return { x: p.side === 'left' ? b.minX : b.maxX, y: clamp(p.y, b.minY, b.maxY) };
}

/** İlk konum: sağ alt, sekme çubuğunun üstü. */
export const defaultPos = (b: Bounds): BubblePos => ({ side: 'right', y: b.maxY });

export function parsePos(raw: string | null): BubblePos | null {
  if (!raw) return null;
  try {
    const v = JSON.parse(raw) as Partial<BubblePos>;
    if ((v.side === 'left' || v.side === 'right') && typeof v.y === 'number' && Number.isFinite(v.y)) return { side: v.side, y: v.y };
  } catch {
    /* bozuk kayıt: varsayılana dön */
  }
  return null;
}

const HIDDEN = [/^\/giris/, /^\/asistan/, /^\/tarayici/, /^\/web-giris/];

/** Balon nerede görünmez: girişsiz, ayar kapalı, klavye açık, belirli sayfalar. */
export function bubbleHidden(o: { authed: boolean; enabled: boolean; keyboard: boolean; pathname: string }): boolean {
  if (!o.authed || !o.enabled || o.keyboard) return true;
  return HIDDEN.some((r) => r.test(o.pathname || '/'));
}

/** Açık ilan detayı rotasından ilan kimliği. */
export function jobFromRoute(pathname: string, params: Record<string, string | string[] | undefined>): string | null {
  const m = /^\/ilan\/([^/]+)/.exec(pathname || '');
  if (!m) return null;
  const p = params.id;
  const id = Array.isArray(p) ? p[0] : p;
  return id ? String(id) : decodeURIComponent(m[1]);
}
