/** Taşıyıcıdan bağımsız kanal. Android: tphBridge (WebMessageListener). Testler: MemoryTransport. */
export interface Transport {
  send(msg: Record<string, unknown>): void;
  onMessage(cb: (msg: any) => void): void;
}

interface BridgeLike {
  postMessage(data: string): void;
  onmessage?: ((e: { data: unknown }) => void) | null;
  addEventListener?: (type: string, cb: (e: { data: unknown }) => void) => void;
}

function parse(data: unknown): any {
  if (typeof data !== "string") return data && typeof data === "object" ? data : null;
  try { return JSON.parse(data); } catch { return null; }
}

export function bridgeTransport(bridge: BridgeLike): Transport {
  return {
    send(msg) { bridge.postMessage(JSON.stringify({ v: 1, ...msg })); },
    onMessage(cb) {
      bridge.onmessage = (e) => { const m = parse(e && e.data); if (m && m.type) cb(m); };
    },
  };
}

/** Testler için: gönderilenleri biriktirir, `deliver` ile motora mesaj verir. */
export class MemoryTransport implements Transport {
  sent: any[] = [];
  private cbs: ((m: any) => void)[] = [];
  send(msg: Record<string, unknown>) { this.sent.push(JSON.parse(JSON.stringify({ v: 1, ...msg }))); }
  onMessage(cb: (m: any) => void) { this.cbs.push(cb); }
  deliver(msg: Record<string, unknown>) { for (const cb of this.cbs) cb({ v: 1, ...msg }); }
  of(type: string) { return this.sent.filter((m) => m.type === type); }
  last(type: string) { const a = this.of(type); return a[a.length - 1]; }
}

export function pickTransport(w: any): Transport | null {
  if (w.__tphTransport && typeof w.__tphTransport.send === "function") return w.__tphTransport as Transport;
  if (w.tphBridge && typeof w.tphBridge.postMessage === "function") return bridgeTransport(w.tphBridge);
  return null;
}
