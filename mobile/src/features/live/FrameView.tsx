/**
 * Titremesiz kare gösterimi: iki Image katmanı (çift tampon). Yeni kare arka katmana
 * yüklenir, onLoad gelince öne alınır; yükleme sürerken gelen kareler yalnızca en
 * sonuncusu tutularak beklenir ve ARADAKİLER HİÇ İŞLENMEZ (Blob kapatılır). Kareler JS'te
 * çözülmez/kodlanmaz (bkz. frameUri), böylece JS iş parçacığı dokunmalara açık kalır.
 */
import { memo, useEffect, useRef, useState } from 'react';
import { Image, StyleSheet, View, type ImageLoadEvent } from 'react-native';
import { blobToFrame, type FrameSrc } from './frameUri';
import { closeBlob } from './useLiveSocket';
import type { Rect, Size } from './geometry';

type Props = {
  subscribe: (f: (d: Blob) => void) => () => void;
  rect: Rect;
  onSize: (s: Size) => void;
  onFps?: (fps: number) => void;
};

function FrameViewImpl({ subscribe, rect, onSize, onFps }: Props) {
  const [layers, setLayers] = useState<[FrameSrc | null, FrameSrc | null]>([null, null]);
  const [front, setFront] = useState<0 | 1>(0);
  const loading = useRef(false);
  const pending = useRef<Blob | null>(null);
  const frontRef = useRef<0 | 1>(0);
  const size = useRef<Size>({ width: 0, height: 0 });
  const shown = useRef<number[]>([]);
  const fpsAt = useRef(0);
  const lastFps = useRef(-1);
  const pushRef = useRef<(b: Blob) => void>(() => {});
  const layersRef = useRef<[FrameSrc | null, FrameSrc | null]>([null, null]);
  const alive = useRef(true);
  const onSizeRef = useRef(onSize);
  onSizeRef.current = onSize;

  const setSize = (s: Size | null) => {
    if (!s || !s.width || !s.height) return;
    if (s.width === size.current.width && s.height === size.current.height) return;
    size.current = s;
    onSizeRef.current(s);
  };

  useEffect(() => {
    alive.current = true;
    const next = () => {
      const p = pending.current;
      pending.current = null;
      if (p) pushRef.current(p);
    };
    const push = (blob: Blob) => {
      if (loading.current) {
        closeBlob(pending.current);
        pending.current = blob;
        return;
      }
      loading.current = true;
      blobToFrame(blob).then(
        (src) => {
          if (!alive.current) return src.release();
          setSize(src.size);
          const back = frontRef.current === 0 ? 1 : 0;
          const n: [FrameSrc | null, FrameSrc | null] = [layersRef.current[0], layersRef.current[1]];
          n[back]?.release();
          n[back] = src;
          layersRef.current = n;
          setLayers(n);
        },
        () => {
          loading.current = false;
          next();
        },
      );
    };
    pushRef.current = push;
    const off = subscribe(push);
    return () => {
      alive.current = false;
      off();
      closeBlob(pending.current);
      pending.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [subscribe]);

  useEffect(
    () => () => {
      layersRef.current[0]?.release();
      layersRef.current[1]?.release();
      layersRef.current = [null, null];
    },
    [],
  );

  const onLoaded = (idx: 0 | 1, e?: ImageLoadEvent) => {
    const src = e?.nativeEvent?.source as { width?: number; height?: number } | undefined;
    if (src?.width && src?.height) setSize({ width: src.width, height: src.height });
    if (idx === frontRef.current) return;
    frontRef.current = idx;
    setFront(idx);
    loading.current = false;
    const now = Date.now();
    shown.current = shown.current.filter((t) => now - t < 2000).concat(now);
    // Saniyede en fazla bir kez ve yalnızca değişince bildir: her kare üst bileşeni yeniden çizmesin.
    const fps = Math.round(shown.current.length / 2);
    if (fps !== lastFps.current && now - fpsAt.current >= 1000) {
      fpsAt.current = now;
      lastFps.current = fps;
      onFps?.(fps);
    }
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
            source={{ uri: layers[i]!.uri }}
            style={[style, { opacity: front === i ? 1 : 0, zIndex: front === i ? 1 : 0 }]}
            fadeDuration={0}
            resizeMode="stretch"
            onLoad={(e) => onLoaded(i, e)}
            onError={() => {
              loading.current = false;
              const p = pending.current;
              pending.current = null;
              if (p) pushRef.current(p);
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
