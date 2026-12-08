/**
 * Kare Blob'u -> Image kaynağı (Android/iOS). Base64 kodlaması yerelde (FileReaderModule)
 * yapılır; JS yalnızca hazır data URI dizesini alır. Boyut Image onLoad'dan okunur.
 */
import { closeBlob } from './useLiveSocket';
import type { Size } from './geometry';

export type FrameSrc = { uri: string; size: Size | null; release: () => void };

const NOOP = () => {};

export function blobToFrame(blob: Blob): Promise<FrameSrc> {
  return new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => {
      closeBlob(blob);
      const res = typeof r.result === 'string' ? r.result : '';
      const comma = res.indexOf(',');
      if (comma < 0) return reject(new Error('kare okunamadı'));
      // WS Blob'unun türü boş gelir; Image'e JPEG olduğunu söyle.
      resolve({ uri: `data:image/jpeg;base64,${res.slice(comma + 1)}`, size: null, release: NOOP });
    };
    r.onerror = () => {
      closeBlob(blob);
      reject(new Error('kare okunamadı'));
    };
    r.readAsDataURL(blob);
  });
}
