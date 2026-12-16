/** Paket dosyaları tarayıcıda: CV PDF yeni sekmede açılır ya da indirilir, ön yazı .txt olarak indirilir. */
import { requestBlob } from '@/api/client';

/** Dosya adında sorun çıkaran karakterleri atar. */
export function safeName(name: string, ext: string): string {
  const base = name.replace(/[\\/:*?"<>|\n\r\t]+/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 80) || 'dosya';
  return `${base}.${ext}`;
}

/** Blob'u indirme olarak kaydeder. */
export function saveBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

const cvBlob = (packetId: string) => requestBlob(`/packets/${packetId}/cv.pdf`);

/** CV PDF'ini yeni sekmede açar. */
export async function openCv(packetId: string): Promise<void> {
  const url = URL.createObjectURL(await cvBlob(packetId));
  window.open(url, '_blank', 'noopener');
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

/** CV PDF'ini indirir. */
export async function downloadCv(packetId: string, name: string): Promise<void> {
  saveBlob(await cvBlob(packetId), safeName(name, 'pdf'));
}

/** Ön yazıyı düz metin dosyası olarak indirir. */
export function downloadText(text: string, name: string) {
  saveBlob(new Blob([text], { type: 'text/plain;charset=utf-8' }), safeName(name, 'txt'));
}
