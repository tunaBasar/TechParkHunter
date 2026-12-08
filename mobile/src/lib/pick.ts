import * as DocumentPicker from 'expo-document-picker';
import type { UploadFile } from '@/api';

/** Belge seçtirir; iptalde null. Web hedefinde gerçek File nesnesi de taşınır. */
export async function pickFile(types: string[]): Promise<UploadFile | null> {
  const r = await DocumentPicker.getDocumentAsync({ type: types, copyToCacheDirectory: true, multiple: false });
  if (r.canceled || !r.assets?.length) return null;
  const a = r.assets[0];
  return { uri: a.uri, name: a.name, mimeType: a.mimeType ?? null, file: (a as { file?: Blob }).file ?? null };
}

export const DOC_TYPES = ['text/markdown', 'text/plain', 'application/pdf', 'text/x-markdown', '*/*'];
export const ZIP_TYPES = ['application/zip', 'application/x-zip-compressed', '*/*'];
