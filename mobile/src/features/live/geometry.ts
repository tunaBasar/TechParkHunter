/**
 * Canlı görünüm geometrisi: sunucu karesinin (CSS piksel) ekrandaki sahneye
 * aspect-fit yerleşimi ve dokunma noktasının 0-1 oransal sayfa koordinatına çevrilmesi.
 * Saf fonksiyonlar, birim testli.
 */
export type Size = { width: number; height: number };
export type Rect = { x: number; y: number; width: number; height: number; scale: number };
/** Sahneye uygulanan yakınlaştırma: merkez etrafında `scale`, ardından (tx, ty) öteleme. */
export type Zoom = { scale: number; tx: number; ty: number };
export const NO_ZOOM: Zoom = { scale: 1, tx: 0, ty: 0 };

/** Kareyi sahneye en-boy oranını koruyarak sığdırır; letterbox payı x/y'dedir. */
export function fitRect(stage: Size, frame: Size): Rect {
  if (stage.width <= 0 || stage.height <= 0 || frame.width <= 0 || frame.height <= 0) {
    return { x: 0, y: 0, width: 0, height: 0, scale: 0 };
  }
  const scale = Math.min(stage.width / frame.width, stage.height / frame.height);
  const width = frame.width * scale;
  const height = frame.height * scale;
  return { x: (stage.width - width) / 2, y: (stage.height - height) / 2, width, height, scale };
}

/** Ekrandaki (sahne yerel) noktayı yakınlaştırma öncesi sahne koordinatına geri çevirir. */
export function unzoom(px: number, py: number, stage: Size, z: Zoom): { x: number; y: number } {
  const cx = stage.width / 2;
  const cy = stage.height / 2;
  const s = z.scale || 1;
  return { x: cx + (px - cx - z.tx) / s, y: cy + (py - cy - z.ty) / s };
}

/** Dokunma -> {x, y} (0-1). Görüntü dışına (letterbox) düşerse null. */
export function mapTap(px: number, py: number, stage: Size, frame: Size, z: Zoom = NO_ZOOM): { x: number; y: number } | null {
  const r = fitRect(stage, frame);
  if (!r.width || !r.height) return null;
  const p = unzoom(px, py, stage, z);
  const x = (p.x - r.x) / r.width;
  const y = (p.y - r.y) / r.height;
  if (x < 0 || x > 1 || y < 0 || y > 1) return null;
  return { x: round4(x), y: round4(y) };
}

export type TapMiss = 'stage-unmeasured' | 'frame-unknown' | 'letterbox';
export type TapTarget = { ok: true; x: number; y: number } | { ok: false; reason: TapMiss };

/**
 * mapTap'in nedenli hâli: dokunma neden gönderilemedi (geliştirici uyarısı için).
 * stage/frame çağrı anındaki GÜNCEL ölçüler olmalı (ilk render'daki değil).
 */
export function tapTarget(px: number, py: number, stage: Size, frame: Size, z: Zoom = NO_ZOOM): TapTarget {
  if (stage.width <= 0 || stage.height <= 0) return { ok: false, reason: 'stage-unmeasured' };
  if (frame.width <= 0 || frame.height <= 0) return { ok: false, reason: 'frame-unknown' };
  const p = mapTap(px, py, stage, frame, z);
  return p ? { ok: true, ...p } : { ok: false, reason: 'letterbox' };
}

/** Ekrandaki parmak hareketini (px) sayfa kaydırmasına (CSS px) çevirir. Parmak yukarı = aşağı kaydır. */
export function dragToScroll(dyScreen: number, stage: Size, frame: Size, z: Zoom = NO_ZOOM): number {
  const r = fitRect(stage, frame);
  const k = r.scale * (z.scale || 1);
  if (!k) return 0;
  return Math.round(-dyScreen / k);
}

/** Yakınlaştırmayı sınırlar: 1-4 kat, görüntü sahne dışına kaçmasın. */
export function clampZoom(z: Zoom, stage: Size): Zoom {
  const scale = Math.min(4, Math.max(1, z.scale));
  const mx = ((scale - 1) * stage.width) / 2;
  const my = ((scale - 1) * stage.height) / 2;
  return { scale, tx: Math.min(mx, Math.max(-mx, z.tx)), ty: Math.min(my, Math.max(-my, z.ty)) };
}

const round4 = (v: number) => Math.round(v * 10000) / 10000;
