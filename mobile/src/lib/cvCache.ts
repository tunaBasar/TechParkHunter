/**
 * Telefondaki CV önbelleği: son N (varsayılan 10, ayar `phone_cv_cache`) paket CV'si cihazda
 * tutulur, yenisi gelince en eski silinir (LRU). Önbellekteki CV sunucuya ulaşılamasa da açılır.
 * Web hedefinde (duman testi) dosya sistemi yok: PDF yeni sekmede açılır, önbellek tutulmaz.
 */
import { Platform } from 'react-native';
import * as Sharing from 'expo-sharing';
import { Directory, File, Paths } from 'expo-file-system';
import { apiUrl, authHeaders, requestBlob } from '@/api/client';

export type CvEntry = { id: string; name: string; ts: number; size: number };
export const DEFAULT_LIMIT = 10;

/** Saf LRU adımı: girdiyi en başa koyar, sınırı aşanları `drop` olarak döner. */
export function lruInsert(index: CvEntry[], entry: CvEntry, limit: number): { index: CvEntry[]; drop: CvEntry[] } {
  const rest = index.filter((e) => e.id !== entry.id);
  const all = [entry, ...rest].sort((a, b) => b.ts - a.ts);
  const n = Math.max(1, Math.floor(limit));
  return { index: all.slice(0, n), drop: all.slice(n) };
}

/** Dokunulan girdinin zamanını tazeler (en son kullanılan en önde). */
export function lruTouch(index: CvEntry[], id: string, now = Date.now()): CvEntry[] {
  return index.map((e) => (e.id === id ? { ...e, ts: now } : e)).sort((a, b) => b.ts - a.ts);
}

const web = Platform.OS === 'web';
const dir = () => new Directory(Paths.document, 'cv-cache');
const indexFile = () => new File(dir(), 'index.json');
const pdfFile = (id: string) => new File(dir(), `${id.replace(/[^A-Za-z0-9_-]/g, '_')}.pdf`);

function ensureDir() {
  const d = dir();
  if (!d.exists) d.create({ intermediates: true, idempotent: true });
}

export function listCachedCvs(): CvEntry[] {
  if (web) return [];
  try {
    const f = indexFile();
    if (!f.exists) return [];
    const v = JSON.parse(f.textSync()) as CvEntry[];
    return Array.isArray(v) ? v.filter((e) => pdfFile(e.id).exists) : [];
  } catch {
    return [];
  }
}

function writeIndex(index: CvEntry[]) {
  ensureDir();
  const f = indexFile();
  if (!f.exists) f.create();
  f.write(JSON.stringify(index));
}

export function clearCvCache() {
  if (web) return;
  const d = dir();
  if (d.exists) d.delete();
}

/** Önbellekte varsa onu, yoksa sunucudan indirip önbelleğe alır. Yerel dosyayı döner. */
export async function getCv(packetId: string, name: string, limit = DEFAULT_LIMIT): Promise<{ file: File; cached: boolean }> {
  ensureDir();
  const target = pdfFile(packetId);
  const index = listCachedCvs();
  if (target.exists) {
    writeIndex(lruTouch(index, packetId));
    return { file: target, cached: true };
  }
  const file = await File.downloadFileAsync(apiUrl(`/packets/${packetId}/cv.pdf`), target, { headers: authHeaders(), idempotent: true });
  const { index: next, drop } = lruInsert(index, { id: packetId, name, ts: Date.now(), size: file.size ?? 0 }, limit);
  drop.forEach((e) => {
    const f = pdfFile(e.id);
    if (f.exists) f.delete();
  });
  writeIndex(next);
  return { file, cached: false };
}

/** PDF'i aç: önce sistem önizlemesi, olmazsa paylaşım sayfası. */
export async function openCv(packetId: string, name: string, limit?: number): Promise<{ cached: boolean }> {
  if (web) {
    const blob = await requestBlob(`/packets/${packetId}/cv.pdf`);
    const url = URL.createObjectURL(blob);
    window.open(url, '_blank', 'noopener');
    setTimeout(() => URL.revokeObjectURL(url), 60_000);
    return { cached: false };
  }
  const { file, cached } = await getCv(packetId, name, limit);
  try {
    if (await file.canPreview()) {
      await file.preview();
      return { cached };
    }
  } catch {
    // önizleme yoksa paylaşıma düş
  }
  await Sharing.shareAsync(file.uri, { mimeType: 'application/pdf', UTI: 'com.adobe.pdf', dialogTitle: name });
  return { cached };
}

/** Paylaş/kaydet (Dosyalar, Drive, mail…). */
export async function shareCv(packetId: string, name: string, limit?: number): Promise<void> {
  if (web) {
    await openCv(packetId, name);
    return;
  }
  const { file } = await getCv(packetId, name, limit);
  await Sharing.shareAsync(file.uri, { mimeType: 'application/pdf', UTI: 'com.adobe.pdf', dialogTitle: name });
}

export async function openCachedFile(id: string, name: string) {
  const f = pdfFile(id);
  if (!f.exists) throw new Error('Dosya önbellekte yok.');
  try {
    if (await f.canPreview()) return await f.preview();
  } catch {
    // paylaşıma düş
  }
  await Sharing.shareAsync(f.uri, { mimeType: 'application/pdf', dialogTitle: name });
}
