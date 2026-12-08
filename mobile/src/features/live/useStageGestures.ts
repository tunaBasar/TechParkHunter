/**
 * Canlı görünüm sahnesinin hareketleri (RNGH 3 hook API): tek dokunma -> tap, tek parmak
 * sürükleme -> sayfa kaydırma, iki parmak -> yerel yakınlaştırma/kaydırma.
 *
 * Tasarım notları (APK 1.0.0 "dokunma sayfaya ulaşmıyor" sağlamlaştırması):
 * - Hook yapılandırmaları BİR KEZ oluşturulur (useMemo, []), geri çağrılar güncel değerleri
 *   `latest` ref'inden okur. Satır içi config her render'da yeni nesne olur ve RNGH 3 her render'da
 *   yerel tarafa setGestureHandlerConfig (resetConfig + updateConfig) ile configureRelations
 *   gönderir; kare akışı render tetiklediği için bu, dokunma sürerken gereksiz yeniden
 *   yapılandırma demekti. Ölçüler (stage/frame/zoom) her zaman çağrı anındaki güncel değerdir.
 * - Config nesneleri satır içi literal olmadığı için worklets eklentisi geri çağrıları worklet'e
 *   çevirmez; olaylar doğrudan JS'te işlenir (runOnJS: true ile aynı davranış, release'te de).
 * - Gönderilemeyen dokunma sessizce yutulmaz: nedeni console.warn ile yazılır.
 */
import { useMemo, useRef } from 'react';
import { useExclusiveGestures, usePanGesture, usePinchGesture, useSimultaneousGestures, useTapGesture } from 'react-native-gesture-handler';
import { dragToScroll, tapTarget, type Size, type TapMiss, type Zoom } from './geometry';
import type { ClientMsg } from './protocol';

export type StageGestureInput = {
  stage: Size;
  frame: Size;
  /** Yakınlaştırma render'lar arasında da değişir (pinch); ref'ten okunur. */
  zoomRef: { current: Zoom };
  send: (m: ClientMsg) => boolean;
  applyZoom: (z: Zoom) => void;
  /** Dokunma sunucuya gitti: görsel/haptik geri bildirim (sahne koordinatı). */
  onTapSent: (x: number, y: number) => void;
};

const MISS_TEXT: Record<TapMiss, string> = {
  'stage-unmeasured': 'sahne henüz ölçülmedi (onLayout gelmedi)',
  'frame-unknown': 'kare boyutu bilinmiyor',
  letterbox: 'dokunma görüntünün dışında (siyah pay)',
};

export function warnTap(reason: TapMiss | 'socket', extra?: Record<string, unknown>) {
  const text = reason === 'socket' ? 'WebSocket açık değil' : MISS_TEXT[reason];
  console.warn(`[canlı] dokunma gönderilmedi: ${text}`, extra ?? '');
}

/** Kaydırma birikimi: parmak hareketlerini ~60 ms'de bir tek `scroll` mesajına toplar. */
export function useScrollBatcher(send: (m: ClientMsg) => boolean) {
  const sendRef = useRef(send);
  sendRef.current = send;
  return useMemo(() => {
    let acc = 0;
    let timer: ReturnType<typeof setTimeout> | null = null;
    const flush = () => {
      if (timer) clearTimeout(timer);
      timer = null;
      const dy = acc;
      acc = 0;
      if (dy) sendRef.current({ type: 'scroll', dy });
    };
    const add = (dy: number) => {
      acc += dy;
      if (!timer) timer = setTimeout(flush, 60);
    };
    return { add, flush };
  }, []);
}

export function useStageGestures(input: StageGestureInput) {
  const latest = useRef(input);
  latest.current = input;
  const scroll = useScrollBatcher(input.send);

  const tapCfg = useMemo(
    () => ({
      runOnJS: true,
      maxDuration: 500, // uzun bas: hiçbir şey (sağ tık yok)
      maxDistance: 16,
      onActivate: (e: { x: number; y: number }) => {
        const { stage, frame, zoomRef, send, onTapSent } = latest.current;
        const zoom = zoomRef.current;
        const t = tapTarget(e.x, e.y, stage, frame, zoom);
        if (!t.ok) {
          warnTap(t.reason, { x: e.x, y: e.y, stage, frame });
          return;
        }
        if (!send({ type: 'tap', x: t.x, y: t.y })) {
          warnTap('socket');
          return;
        }
        onTapSent(e.x, e.y);
      },
    }),
    [],
  );
  const scrollCfg = useMemo(
    () => ({
      runOnJS: true,
      maxPointers: 1,
      minDistance: 10,
      onUpdate: (e: { changeY: number }) => {
        const { stage, frame, zoomRef } = latest.current;
        scroll.add(dragToScroll(e.changeY, stage, frame, zoomRef.current));
      },
      onDeactivate: () => scroll.flush(),
    }),
    [scroll],
  );
  const pinchCfg = useMemo(
    () => ({
      runOnJS: true,
      onUpdate: (e: { scaleChange: number; focalX: number; focalY: number }) => {
        const { stage, zoomRef, applyZoom } = latest.current;
        const z = zoomRef.current;
        const k = e.scaleChange;
        const fx = e.focalX - stage.width / 2;
        const fy = e.focalY - stage.height / 2;
        applyZoom({ scale: z.scale * k, tx: fx - (fx - z.tx) * k, ty: fy - (fy - z.ty) * k });
      },
    }),
    [],
  );
  const pan2Cfg = useMemo(
    () => ({
      runOnJS: true,
      minPointers: 2,
      onUpdate: (e: { changeX: number; changeY: number }) => {
        const { zoomRef, applyZoom } = latest.current;
        const z = zoomRef.current;
        applyZoom({ scale: z.scale, tx: z.tx + e.changeX, ty: z.ty + e.changeY });
      },
    }),
    [],
  );

  const tapG = useTapGesture(tapCfg);
  const scrollG = usePanGesture(scrollCfg);
  const pinchG = usePinchGesture(pinchCfg);
  const pan2G = usePanGesture(pan2Cfg);
  const twoFinger = useSimultaneousGestures(pinchG, pan2G);
  // Öncelik: iki parmak > sürükleme > dokunma. Dokunma, sürükleme başarısız olunca (parmak
  // kalkınca, 10 px'ten az hareket) etkinleşir.
  const composed = useExclusiveGestures(twoFinger, scrollG, tapG);
  // Bileşik nesne her render'da yeni üretilir; alt hareketler değişmedikçe aynısını kullan ki
  // dedektör ilişkileri (configureRelations) her karede yeniden kurulmasın.
  const stable = useRef(composed);
  const parts = [tapG, scrollG, pinchG, pan2G];
  const prev = useRef(parts);
  if (parts.some((g, i) => g !== prev.current[i])) {
    prev.current = parts;
    stable.current = composed;
  }
  return { gesture: stable.current, flushScroll: scroll.flush, addScroll: scroll.add };
}
