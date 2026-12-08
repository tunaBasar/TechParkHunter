/** Kare Blob'u -> Image kaynağı (tarayıcı): nesne URL'si, boyut JPEG başlığından. */
import { jpegSize } from './protocol';
import type { Size } from './geometry';

export type FrameSrc = { uri: string; size: Size | null; release: () => void };

export async function blobToFrame(blob: Blob): Promise<FrameSrc> {
  const head = new Uint8Array(await blob.slice(0, 64 * 1024).arrayBuffer());
  const uri = URL.createObjectURL(blob);
  return { uri, size: jpegSize(head), release: () => URL.revokeObjectURL(uri) };
}
