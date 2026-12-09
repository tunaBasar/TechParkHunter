// Yan etkili modül: Port taşıyıcısını motordan önce kurar (ES import sırası).
import { installPortTransport } from "./port";

declare const chrome: any;
declare const browser: any;
const rt = (typeof browser !== "undefined" && browser.runtime) || (typeof chrome !== "undefined" && chrome.runtime);
if (rt && typeof rt.connect === "function" && !(window as any).__tphEngine) installPortTransport(window, rt);
