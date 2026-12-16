/**
 * Kurulu işareti: web uygulaması eklentiyi `<html data-tph-extension>` özniteliğinden tanır.
 * Yalnız kullanıcının kayıtlı sunucu adresinin kökeninde, yalnız bu işaret konur. Sayfadan veri okunmaz, form doldurulmaz.
 * Gömülü varsayılan adres kullanılmaz: sunucu ayarlanmamışsa hiçbir şey yapılmaz.
 */
export const MARKER_ATTR = "data-tph-extension";

export function serverOrigin(server: string | null | undefined): string | null {
  if (!server || !server.trim()) return null;
  try {
    const u = new URL(server.trim());
    return u.protocol === "https:" || u.protocol === "http:" ? u.origin : null;
  } catch { return null; }
}

/** Sayfa, kayıtlı sunucunun kökeninde mi? */
export function shouldMark(server: string | null | undefined, pageUrl: string): boolean {
  const o = serverOrigin(server);
  if (!o) return false;
  try { return new URL(pageUrl).origin === o; } catch { return false; }
}

export type MarkerDeps = {
  /** Kayıtlı sunucu adresi (varsayılan eklenmeden), yoksa null. */
  getServer(): Promise<string | null>;
  /** O köken için host izni var mı? */
  hasOrigin(origin: string): Promise<boolean>;
  /** Üst çerçevede özniteliği koy. */
  setMarker(tabId: number, version: string): Promise<void>;
  version: string;
};

/** Gezinti bittiğinde çağrılır. İşaret koyulduysa true. */
export async function markIfServerPage(deps: MarkerDeps, tabId: number, frameId: number, url: string): Promise<boolean> {
  if (frameId !== 0) return false;
  try {
    const server = await deps.getServer();
    if (!shouldMark(server, url)) return false;
    if (!(await deps.hasOrigin(new URL(url).origin + "/*"))) return false;
    await deps.setMarker(tabId, deps.version);
    return true;
  } catch { return false; }
}
