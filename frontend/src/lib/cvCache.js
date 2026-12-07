// Telefonda son N (varsayılan 10) CV PDF'i Cache Storage'da tutulur; yenisi gelince en eskisi silinir.
import { api } from './api.js';

const CACHE = 'tph-cv-v1';
const INDEX = 'tph_cv_index';
export const DEFAULT_LIMIT = 10;

const readIndex = () => {
  try { return JSON.parse(localStorage.getItem(INDEX) || '[]'); } catch { return []; }
};
const writeIndex = (l) => localStorage.setItem(INDEX, JSON.stringify(l));
const keyOf = (id) => `/__cv/${encodeURIComponent(id)}.pdf`;

export const listCachedCvs = () => readIndex().sort((a, b) => b.ts - a.ts);
export const cacheLimit = () => Number(localStorage.getItem('tph_cv_limit')) || DEFAULT_LIMIT;
export const setCacheLimit = (n) => localStorage.setItem('tph_cv_limit', String(n));

async function store(id, name, blob, limit) {
  if (!('caches' in window)) return;
  const cache = await caches.open(CACHE);
  await cache.put(keyOf(id), new Response(blob, { headers: { 'Content-Type': 'application/pdf' } }));
  let idx = readIndex().filter((e) => e.id !== id);
  idx.push({ id, name, ts: Date.now(), size: blob.size });
  idx.sort((a, b) => b.ts - a.ts);
  const drop = idx.slice(limit);
  idx = idx.slice(0, limit);
  await Promise.all(drop.map((e) => cache.delete(keyOf(e.id))));
  writeIndex(idx);
}

/** Önbellekte varsa onu, yoksa sunucudan indirip önbelleğe alarak PDF Blob döner. */
export async function getCv(id, name, limit = cacheLimit()) {
  if ('caches' in window) {
    const hit = await (await caches.open(CACHE)).match(keyOf(id));
    if (hit) return { blob: await hit.blob(), cached: true };
  }
  const blob = await api.packets.cv(id);
  await store(id, name, blob, limit);
  return { blob, cached: false };
}

export async function clearCvCache() {
  if ('caches' in window) await caches.delete(CACHE);
  writeIndex([]);
}

export function openBlob(blob) {
  const url = URL.createObjectURL(blob);
  window.open(url, '_blank', 'noopener');
  setTimeout(() => URL.revokeObjectURL(url), 60000);
}
