/**
 * Masaüstü eklentisi taşıyıcısı: `chrome.runtime.connect` bağlantısı (Port).
 * Her çerçevedeki motor kendi bağlantısını açar; arka plan betiği çerçeveyi `sender.frameId` ile tanır.
 * Mesajlar Faz B protokolüyle aynı `{v: 1, type, ...}`, JSON nesnesi olarak taşınır.
 * Arka plan betiği uyuyup bağlantı koparsa bir sonraki gönderimde yeniden bağlanır ve son `hello`yu tekrarlar.
 */
import type { Transport } from "../transport";

export interface PortLike {
  postMessage(msg: unknown): void;
  onMessage: { addListener(cb: (msg: any) => void): void };
  onDisconnect: { addListener(cb: () => void): void };
}

export const PORT_NAME = "tph-engine";

export function portTransport(connect: () => PortLike): Transport & { reconnects: number } {
  let port: PortLike | null = null;
  const cbs: ((m: any) => void)[] = [];
  let lastHello: Record<string, unknown> | null = null;
  const t = {
    reconnects: 0,
    send(msg: Record<string, unknown>) {
      const m: Record<string, unknown> = { v: 1, ...msg };
      if (m.type === "hello") lastHello = m;
      const fresh = !port;
      const p = ensure();
      if (!p) return;
      try {
        if (fresh && t.reconnects > 0 && lastHello && m.type !== "hello") p.postMessage(lastHello);
        p.postMessage(m);
      } catch { port = null; }
    },
    onMessage(cb: (m: any) => void) { cbs.push(cb); },
  };
  function ensure(): PortLike | null {
    if (port) return port;
    try {
      const p = connect();
      port = p;
      p.onMessage.addListener((raw) => {
        let m = raw;
        if (typeof raw === "string") { try { m = JSON.parse(raw); } catch { return; } }
        if (m && typeof m === "object" && m.type) for (const cb of cbs) cb(m);
      });
      p.onDisconnect.addListener(() => { if (port === p) { port = null; t.reconnects += 1; } });
      return p;
    } catch { return null; }
  }
  ensure();
  return t;
}

/** İçerik betiğinde: `window.__tphTransport`'u kurar; motor (`src/index.ts`) onu `pickTransport` ile alır. */
export function installPortTransport(w: any, runtime: { connect(info: { name: string }): PortLike }) {
  if (w.__tphTransport) return w.__tphTransport as Transport;
  w.__tphTransport = portTransport(() => runtime.connect({ name: PORT_NAME }));
  return w.__tphTransport as Transport;
}
