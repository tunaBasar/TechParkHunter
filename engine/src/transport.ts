/** Taşıyıcıdan bağımsız kanal. Eklenti: Port taşıyıcısı (transports/port). Testler: MemoryTransport. */
export interface Transport {
  send(msg: Record<string, unknown>): void;
  onMessage(cb: (msg: any) => void): void;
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
  return null;
}
