/**
 * Titremesiz kare gösterimi: iki Image katmanı (çift tampon). Yeni kare arka katmana
 * yüklenir, onLoad gelince öne alınır; yükleme sürerken gelen kareler yalnızca en
 * sonuncusu tutularak beklenir (yavaş cihazda kuyruk birikmez).
 */
import { memo, useEffect, useRef, useState } from 'react';
import { Image, StyleSheet, View } from 'react-native';
import { jpegSize, toBase64 } from './protocol';
import type { Rect, Size } from './geometry';

type Props = {
  subscribe: (f: (d: ArrayBuffer) => void) => () => void;
  rect: Rect;
  onSize: (s: Size) => void;
  onFps?: (fps: number) => void;
};

function FrameViewImpl({ subscribe, rect, onSize, onFps }: Props) {
  const [layers, setLayers] = useState<[string | null, string | null]>([null, null]);
  const [front, setFront] = useState<0 | 1>(0);
  const loading = useRef(false);
  const pending = useRef<string | null>(null);
  const frontRef = useRef<0 | 1>(0);
  const size = useRef<Size>({ width: 0, height: 0 });
  const shown = useRef<number[]>([]);

  useEffect(() => {
    const push = (uri: string) => {
      if (loading.current) {
        pending.current = uri;
        return;
      }
      loading.current = true;
      const back = frontRef.current === 0 ? 1 : 0;
      setLayers((l) => {
        const n: [string | null, string | null] = [l[0], l[1]];
        n[back] = uri;
        return n;
      });
    };
    const off = subscribe((buf) => {
      const s = jpegSize(buf);
      if (s && (s.width !== size.current.width || s.height !== size.current.height)) {
        size.current = s;
        onSize(s);
      }
      push(`data:image/jpeg;base64,${toBase64(buf)}`);
    });
    pushRef.current = push;
    return off;
  }, [subscribe, onSize]);
  const pushRef = useRef<(u: string) => void>(() => {});

  const onLoaded = (idx: 0 | 1) => {
    if (idx === frontRef.current) return;
    frontRef.current = idx;
    setFront(idx);
    loading.current = false;
    const now = Date.now();
    shown.current = shown.current.filter((t) => now - t < 2000).concat(now);
    onFps?.(shown.current.length / 2);
    const p = pending.current;
    pending.current = null;
    if (p) pushRef.current(p);
  };

  const style = { position: 'absolute' as const, left: rect.x, top: rect.y, width: rect.width, height: rect.height };
  return (
    <View style={StyleSheet.absoluteFill} pointerEvents="none">
      {([0, 1] as const).map((i) =>
        layers[i] ? (
          <Image
            key={i}
            source={{ uri: layers[i]! }}
            style={[style, { opacity: front === i ? 1 : 0, zIndex: front === i ? 1 : 0 }]}
            fadeDuration={0}
            resizeMode="stretch"
            onLoad={() => onLoaded(i)}
            onError={() => {
              loading.current = false;
            }}
            accessible={front === i}
            accessibilityLabel="Sunucudaki tarayıcının canlı görüntüsü"
          />
        ) : null,
      )}
    </View>
  );
}

export const FrameView = memo(FrameViewImpl);
