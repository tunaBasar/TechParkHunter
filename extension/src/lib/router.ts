/**
 * Arka plan yönlendiricisi: çerçeve başına motor bağlantıları (tabId + sender.frameId), sekme oturumları ve yan panel
 * abonelikleri. Tarayıcıdan bağımsız; background.ts gerçek chrome API'lerini bağlar, testler sahte bağlantı verir.
 */
import { PORT_NAME } from "../../../engine/src/transports/port";
import { TabHost, type HostApi } from "./host";
import type { HostCmd } from "./protocol";

export const PANEL_PORT = "tph-panel";

export interface RPort {
  name: string;
  sender?: { tab?: { id?: number; url?: string }; frameId?: number; url?: string };
  postMessage(m: unknown): void;
  onMessage: { addListener(cb: (m: any) => void): void };
  onDisconnect: { addListener(cb: () => void): void };
}

export type PanelMsg =
  | { type: "watch"; tabId: number | null }
  | { type: "arm"; tabId: number; jobId?: string | null; url?: string }
  | { type: "open"; url: string; jobId?: string | null }
  | { type: "approve"; tabId: number }
  | { type: "cancel_ea"; tabId: number }
  | { type: "ping" };

export interface RouterEnv {
  api: HostApi;
  inject(tabId: number, frameIds?: number[]): Promise<void>;
  openTab(url: string): Promise<number | undefined>;
  notify(tabId: number, kind: "easy_apply" | "done", title: string, message: string): void;
}

export class Router {
  /** tabId -> frameId -> bağlantı */
  ports = new Map<number, Map<number, RPort>>();
  hosts = new Map<number, TabHost>();
  panels = new Map<RPort, number | null>();

  constructor(private env: RouterEnv) {}

  host(tabId: number): TabHost {
    let h = this.hosts.get(tabId);
    if (!h) {
      h = new TabHost(tabId, {
        api: this.env.api,
        post: (t, f, cmd) => this.post(t, f, cmd),
        inject: (t, ids) => this.env.inject(t, ids),
        notify: (t, k, ti, m) => this.env.notify(t, k, ti, m),
        changed: (t) => this.push(t),
      });
      this.hosts.set(tabId, h);
    }
    return h;
  }

  post(tabId: number, frameId: number, cmd: HostCmd): boolean {
    const p = this.ports.get(tabId)?.get(frameId);
    if (!p) return false;
    try { p.postMessage(cmd); return true; } catch { return false; }
  }

  onConnect(port: RPort) {
    if (port.name === PORT_NAME) return this.engineConnected(port);
    if (port.name === PANEL_PORT) return this.panelConnected(port);
  }

  private engineConnected(port: RPort) {
    const tabId = port.sender?.tab?.id;
    const frameId = port.sender?.frameId ?? 0;
    if (tabId === undefined || tabId < 0) return;
    let m = this.ports.get(tabId);
    if (!m) { m = new Map(); this.ports.set(tabId, m); }
    m.set(frameId, port);
    const frameUrl = port.sender?.url ?? "";
    port.onMessage.addListener((msg) => this.host(tabId).onEngine(frameId, frameUrl, msg));
    port.onDisconnect.addListener(() => {
      const mm = this.ports.get(tabId);
      if (mm && mm.get(frameId) === port) mm.delete(frameId);
    });
  }

  private panelConnected(port: RPort) {
    this.panels.set(port, null);
    port.onDisconnect.addListener(() => this.panels.delete(port));
    port.onMessage.addListener((m: PanelMsg) => void this.panelMsg(port, m));
  }

  async panelMsg(port: RPort, m: PanelMsg) {
    switch (m.type) {
      case "watch":
        this.panels.set(port, m.tabId);
        if (m.tabId !== null) port.postMessage({ type: "state", view: this.host(m.tabId).view() });
        return;
      case "arm":
        this.panels.set(port, m.tabId);
        await this.host(m.tabId).arm(m.jobId ?? null, m.url);
        return;
      case "open": {
        const tabId = await this.env.openTab(m.url);
        if (tabId === undefined) return;
        this.panels.set(port, tabId);
        const h = this.host(tabId);
        h.url = m.url;
        await h.arm(m.jobId ?? null);
        return;
      }
      case "approve":
        await this.host(m.tabId).approve();
        return;
      case "cancel_ea":
        this.host(m.tabId).cancelEa();
        return;
      case "ping":
        return;
    }
  }

  push(tabId: number) {
    const h = this.hosts.get(tabId);
    if (!h) return;
    const view = h.view();
    for (const [p, t] of this.panels) if (t === tabId) { try { p.postMessage({ type: "state", view }); } catch { /* panel kapandı */ } }
  }

  /** webNavigation: ana çerçevede yeni belge. */
  navCommitted(tabId: number, frameId: number, url: string) {
    if (frameId === 0) {
      this.ports.get(tabId)?.clear();
      this.hosts.get(tabId)?.topNavigated(url);
    }
  }

  /** webNavigation: çerçeve yüklendi. Doldurma açık sekmede motor yeni çerçeveye de konur. */
  navCompleted(tabId: number, frameId: number) {
    const h = this.hosts.get(tabId);
    if (!h?.armed) return;
    if (this.ports.get(tabId)?.has(frameId)) return;
    void this.env.inject(tabId, [frameId]).catch(() => {});
  }

  tabRemoved(tabId: number) {
    this.hosts.delete(tabId);
    this.ports.delete(tabId);
  }
}
