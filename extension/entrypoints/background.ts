/**
 * Arka plan: motor bağlantılarını çerçeve başına tutar (sender.frameId), yan panele yönlendirir, sunucuyla konuşur.
 * Motor yalnız bilinen başvuru alan adlarında (manifest içerik betiği) ya da kullanıcı "Doldur"a basınca konur.
 */
import { api, downloadCv } from "../src/lib/api";
import { Router } from "../src/lib/router";
import { MARKER_ATTR, markIfServerPage } from "../src/lib/marker";

const ARMED_KEY = "tph_armed";

export default defineBackground(() => {
  const ext: typeof chrome = (globalThis as any).browser ?? chrome;

  const router = new Router({
    api: { ...api, downloadCv },
    async inject(tabId, frameIds) {
      await ext.scripting.executeScript({
        target: frameIds ? { tabId, frameIds } : { tabId, allFrames: true },
        files: ["engine.js"],
      });
    },
    async openTab(url) {
      const t = await ext.tabs.create({ url, active: true });
      return t.id;
    },
    notify(tabId, kind, title, message) {
      try {
        ext.notifications.create(`tph:${kind}:${tabId}:${Date.now()}`, {
          type: "basic", iconUrl: ext.runtime.getURL("/icon/128.png"), title, message, priority: 0,
        });
      } catch { /* bildirim izni yoksa sessiz */ }
    },
  });

  // Doldurma açık sekmeler arka plan uyuyup uyanınca da açık kalsın.
  const saveArmed = () => {
    const armed: Record<string, string | null> = {};
    for (const [id, h] of router.hosts) if (h.armed) armed[id] = h.jobId;
    void ext.storage.session?.set({ [ARMED_KEY]: armed }).catch(() => {});
  };
  const restored = (async () => {
    try {
      const r = await ext.storage.session.get(ARMED_KEY);
      const armed = (r[ARMED_KEY] ?? {}) as Record<string, string | null>;
      for (const [id, jobId] of Object.entries(armed)) {
        const h = router.host(Number(id));
        h.armed = true;
        h.jobId = jobId;
        void h.prepare();
      }
    } catch { /* storage.session yok */ }
  })();
  const origPush = router.push.bind(router);
  router.push = (tabId: number) => { origPush(tabId); saveArmed(); };

  // Dinleyiciler eşzamanlı bağlanır; ilk hello kaybolmasın.
  ext.runtime.onConnect.addListener((port) => router.onConnect(port as any));
  void restored;

  ext.webNavigation.onCommitted.addListener((d) => router.navCommitted(d.tabId, d.frameId, d.url));
  ext.webNavigation.onCompleted.addListener((d) => router.navCompleted(d.tabId, d.frameId));

  // Web uygulamasına "eklenti kurulu" işareti: yalnız kayıtlı sunucu kökeninde, yalnız öznitelik.
  const markerDeps = {
    version: ext.runtime.getManifest().version,
    async getServer() {
      const r = await ext.storage.local.get("tph_session");
      return ((r.tph_session ?? {}) as { server?: string }).server || null;
    },
    hasOrigin: (origin: string) => ext.permissions.contains({ origins: [origin] }),
    async setMarker(tabId: number, version: string) {
      await ext.scripting.executeScript({
        target: { tabId },
        args: [MARKER_ATTR, version],
        func: (attr: string, v: string) => { document.documentElement.setAttribute(attr, v); },
      });
    },
  };
  const mark = (d: { tabId: number; frameId: number; url: string }) => { void markIfServerPage(markerDeps, d.tabId, d.frameId, d.url); };
  ext.webNavigation.onCommitted.addListener(mark);
  ext.webNavigation.onCompleted.addListener(mark);
  ext.tabs.onRemoved.addListener((tabId) => { router.tabRemoved(tabId); saveArmed(); });

  // Simgeye basınca yan panel açılır.
  if (!import.meta.env.FIREFOX) {
    void (ext as any).sidePanel?.setPanelBehavior?.({ openPanelOnActionClick: true }).catch(() => {});
  } else {
    (ext as any).action?.onClicked?.addListener(() => { void (globalThis as any).browser?.sidebarAction?.toggle?.(); });
  }

  // Bildirime basınca ilgili sekmeye geç ve paneli açmayı dene.
  ext.notifications.onClicked.addListener((id) => {
    const m = /^tph:[a-z_]+:(\d+):/.exec(id);
    if (!m) return;
    const tabId = Number(m[1]);
    ext.notifications.clear(id);
    void ext.tabs.update(tabId, { active: true }).then((t) => {
      if (t?.windowId !== undefined) void ext.windows.update(t.windowId, { focused: true });
      try { void (ext as any).sidePanel?.open?.({ tabId })?.catch?.(() => {}); } catch { /* jest gerekir */ }
    }).catch(() => {});
  });
});
