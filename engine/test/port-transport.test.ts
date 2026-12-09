import { describe, expect, it } from "vitest";
import { portTransport, installPortTransport, type PortLike } from "../src/transports/port";

class FakePort implements PortLike {
  posted: any[] = [];
  private msgCbs: ((m: any) => void)[] = [];
  private discCbs: (() => void)[] = [];
  dead = false;
  postMessage(m: unknown) { if (this.dead) throw new Error("disconnected"); this.posted.push(m); }
  onMessage = { addListener: (cb: (m: any) => void) => { this.msgCbs.push(cb); } };
  onDisconnect = { addListener: (cb: () => void) => { this.discCbs.push(cb); } };
  emit(m: any) { for (const c of this.msgCbs) c(m); }
  disconnect() { this.dead = true; for (const c of this.discCbs) c(); }
}

describe("portTransport", () => {
  it("sends v:1 objects and delivers host messages", () => {
    const ports: FakePort[] = [];
    const t = portTransport(() => { const p = new FakePort(); ports.push(p); return p; });
    const got: any[] = [];
    t.onMessage((m) => got.push(m));
    t.send({ type: "hello", frame: { url: "x", top: true } });
    expect(ports[0].posted[0]).toMatchObject({ v: 1, type: "hello" });
    ports[0].emit({ v: 1, type: "fill" });
    ports[0].emit(JSON.stringify({ v: 1, type: "answers", items: [] }));
    ports[0].emit({ nope: 1 });
    ports[0].emit("bozuk{");
    expect(got.map((m) => m.type)).toEqual(["fill", "answers"]);
  });

  it("reconnects after disconnect and replays last hello", () => {
    const ports: FakePort[] = [];
    const t = portTransport(() => { const p = new FakePort(); ports.push(p); return p; });
    const got: any[] = [];
    t.onMessage((m) => got.push(m.type));
    t.send({ type: "hello", frame: { url: "a", top: true }, form: {} });
    ports[0].disconnect();
    t.send({ type: "fill_result", filled: [] });
    expect(ports.length).toBe(2);
    expect(ports[1].posted.map((m) => m.type)).toEqual(["hello", "fill_result"]);
    ports[1].emit({ v: 1, type: "answers", items: [] });
    expect(got).toEqual(["answers"]);
  });

  it("install is idempotent and engine picks it up", async () => {
    const w: any = {};
    const rt = { n: 0, connect() { this.n++; return new FakePort(); } };
    const a = installPortTransport(w, rt);
    const b = installPortTransport(w, rt);
    expect(a).toBe(b);
    expect(rt.n).toBe(1);
    const { pickTransport } = await import("../src/transport");
    expect(pickTransport(w)).toBe(a);
  });
});
