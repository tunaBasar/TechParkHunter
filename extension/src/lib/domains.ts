/** Motorun kendiliğinden çalıştığı bilinen başvuru alan adları (manifest içerik betiği eşleşmeleri). */
export const KNOWN_MATCHES = [
  "https://*.greenhouse.io/*",
  "https://jobs.lever.co/*",
  "https://jobs.ashbyhq.com/*",
  "https://apply.workable.com/*",
  "https://jobs.smartrecruiters.com/*",
  "https://*.myworkdayjobs.com/*",
  "https://www.linkedin.com/jobs/*",
  "https://*.kariyer.net/*",
  "https://*.youthall.com/*",
];

export const DEFAULT_SERVER = "http://127.0.0.1:8765";

/** Basit eşleme deseni karşılaştırıcısı (yalnız https, *.alt alan, yol öneki). */
export function matchesPattern(pattern: string, url: string): boolean {
  let u: URL;
  try { u = new URL(url); } catch { return false; }
  const m = /^(https?|\*):\/\/([^/]+)(\/.*)$/.exec(pattern);
  if (!m) return false;
  const [, scheme, host, path] = m;
  if (scheme !== "*" && u.protocol !== `${scheme}:`) return false;
  if (host.startsWith("*.")) {
    const base = host.slice(2);
    if (u.hostname !== base && !u.hostname.endsWith(`.${base}`)) return false;
  } else if (host !== "*" && u.hostname !== host) return false;
  const prefix = path.endsWith("*") ? path.slice(0, -1) : path;
  return path.endsWith("*") ? u.pathname.startsWith(prefix) : u.pathname === path;
}

export const isKnownApplyUrl = (url: string) => KNOWN_MATCHES.some((p) => matchesPattern(p, url));

/** Sunucu adresi için izin deseni. */
export function originPattern(server: string): string | null {
  try { const u = new URL(localServer(server)); return `${u.protocol}//${u.hostname}/*`; } catch { return null; }
}

export function localServer(value: string): string {
  const u = new URL(value.trim());
  if (u.protocol !== "http:" || u.hostname !== "127.0.0.1" || u.username || u.password || u.pathname !== "/" || u.search || u.hash) throw new Error("Yalnız http://127.0.0.1:PORT adresi kullanılabilir.");
  return u.origin;
}
