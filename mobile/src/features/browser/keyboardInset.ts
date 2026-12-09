import { useEffect, useRef, useState, type RefObject } from 'react';
import { Keyboard, Platform } from 'react-native';

export type Measurable = { measureInWindow(cb: (x: number, y: number, w: number, h: number) => void): void };

export type KbState = { height: number; overlap: number | null };

/** Kapsayıcı alt boşluğu: ölçülen çakışma varsa o (pencere zaten küçüldüyse 0), yoksa klavye yüksekliği. */
export function kbLayout(kb: KbState | number): { paddingBottom: number; panelHidden: boolean } {
  const s = typeof kb === 'number' ? { height: kb, overlap: null } : kb;
  const h = Math.max(0, Math.round(s.height));
  const pad = s.overlap == null ? h : Math.max(0, Math.round(s.overlap));
  return { paddingBottom: h > 0 ? pad : 0, panelHidden: h > 0 };
}

/** Kök görünümün alt kenarı ile klavye üst kenarı arasındaki çakışma. */
export function kbOverlap(rootBottom: number, keyboardScreenY: number): number {
  return Math.max(0, rootBottom - keyboardScreenY);
}

export const SCROLL_DELAY_MS = 150;
export const MEASURE_TIMEOUT_MS = 100;

/** Klavye durumunu izler; açıldıktan kısa süre sonra onShown bir kez çağrılır. */
export function useKeyboardInset(root: RefObject<Measurable | null>, onShown?: () => void): KbState {
  const [s, setS] = useState<KbState>({ height: 0, overlap: null });
  const cb = useRef(onShown);
  cb.current = onShown;
  useEffect(() => {
    if (Platform.OS !== 'android') return;
    let timer: ReturnType<typeof setTimeout> | null = null;
    let seq = 0;
    const show = Keyboard.addListener('keyboardDidShow', (e) => {
      const height = e?.endCoordinates?.height ?? 0;
      const screenY = e?.endCoordinates?.screenY;
      const my = ++seq;
      let measured = false;
      const node = root.current;
      if (node && typeof node.measureInWindow === 'function' && typeof screenY === 'number') {
        try {
          node.measureInWindow((_x, y, _w, h) => {
            if (my !== seq) return;
            measured = true;
            const ok = Number.isFinite(y) && Number.isFinite(h) && h > 0;
            setS({ height, overlap: ok ? kbOverlap(y + h, screenY) : null });
          });
        } catch {
          // ölçüm yoksa yükseklik
        }
      }
      const fallback = () => {
        if (!measured && my === seq) setS({ height, overlap: null });
      };
      // Ölçüm geç gelirse ya da hiç gelmezse bugünkü yükseklik davranışı.
      if (!measured) setTimeout(fallback, MEASURE_TIMEOUT_MS);
      if (timer) clearTimeout(timer);
      timer = setTimeout(() => cb.current?.(), SCROLL_DELAY_MS);
    });
    const hide = Keyboard.addListener('keyboardDidHide', () => {
      seq++;
      if (timer) clearTimeout(timer);
      timer = null;
      setS({ height: 0, overlap: null });
    });
    return () => {
      if (timer) clearTimeout(timer);
      show.remove();
      hide.remove();
    };
  }, [root]);
  return s;
}
