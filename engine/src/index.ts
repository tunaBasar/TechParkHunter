import { Engine } from "./engine";
import { pickTransport } from "./transport";

declare const __ENGINE_BUILD__: string;

// Her çerçevede belge başında (ya da sonradan evaluateJavascript ile) çalışır; tek kez kurulur.
(function install(w: any) {
  if (w.__tphEngine) return;
  const boot = () => {
    if (w.__tphEngine) return true;
    const t = pickTransport(w);
    if (!t) return false;
    const e = new Engine(w, t);
    w.__tphEngine = { engine: e, version: typeof __ENGINE_BUILD__ === "string" ? __ENGINE_BUILD__ : "dev" };
    e.start();
    return true;
  };
  if (boot()) return;
  // Taşıyıcı henüz yoksa DOM hazır olunca bir kez daha dene.
  const retry = () => { boot(); };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", retry, { once: true });
  else setTimeout(retry, 0);
})(window);
