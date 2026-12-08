import { textOf } from "./text";

const NO_LAYOUT = typeof navigator !== "undefined" && /jsdom/i.test(navigator.userAgent || "");

/** Üst öğe; açık shadow root sınırında host'a çıkar. */
export function parentOf(n: Node): Element | null {
  if (n.parentElement) return n.parentElement;
  const p = n.parentNode as any;
  return p && p.host ? (p.host as Element) : null;
}

/** querySelectorAll + açık shadow root'lar (kapalılar görünmez, kapsam dışı). */
export function deepAll(root: ParentNode, sel: string): Element[] {
  const out = Array.from(root.querySelectorAll(sel));
  for (const h of shadowHosts(root)) out.push(...deepAll((h as any).shadowRoot as ShadowRoot, sel));
  return out;
}

export function shadowHosts(root: ParentNode): Element[] {
  const out: Element[] = [];
  for (const e of Array.from(root.querySelectorAll("*"))) if ((e as any).shadowRoot) out.push(e);
  return out;
}

/** Öğenin kökü (belge ya da shadow root) üzerinde id araması. */
export function byId(el: Node, id: string): Element | null {
  const r = el.getRootNode() as Document | ShadowRoot;
  return (r && typeof (r as any).getElementById === "function" ? (r as any).getElementById(id) : null)
    || (el.ownerDocument ? el.ownerDocument.getElementById(id) : null);
}

export function isVisible(el: Element | null): boolean {
  if (!el || !el.isConnected) return false;
  const he = el as HTMLElement;
  if (!NO_LAYOUT) {
    if (he.getClientRects().length === 0) return false;
    const s = getComputedStyle(he);
    return s.visibility !== "hidden" && s.display !== "none";
  }
  for (let n: Element | null = el; n && n.nodeType === 1; n = parentOf(n)) {
    if ((n as HTMLElement).hidden) return false;
    const s = (n.ownerDocument.defaultView || window).getComputedStyle(n);
    if (s.display === "none" || s.visibility === "hidden") return false;
  }
  return true;
}

/** Görünmez dosya alanları (gizli input + özel buton) yaygın: ata zinciri display:none değilse kabul. */
export function isRenderedLoose(el: Element): boolean {
  for (let n: Element | null = parentOf(el); n && n.nodeType === 1; n = parentOf(n)) {
    if ((n as HTMLElement).hidden) return false;
    const s = (n.ownerDocument.defaultView || window).getComputedStyle(n);
    if (s.display === "none") return false;
  }
  return el.isConnected;
}

function protoSetter(el: Element, prop: string): ((v: unknown) => void) | null {
  let p: any = Object.getPrototypeOf(el);
  while (p) {
    const d = Object.getOwnPropertyDescriptor(p, prop);
    if (d && d.set) return d.set;
    p = Object.getPrototypeOf(p);
  }
  return null;
}

function fire(el: Element, type: string) {
  const W = (el.ownerDocument.defaultView || window) as any;
  const ev = type === "blur" || type === "focusout" ? new W.FocusEvent(type, { bubbles: type === "focusout" }) : new W.Event(type, { bubbles: true });
  el.dispatchEvent(ev);
}

/** React/Vue uyumlu yazma: yerel value setter + input/change/blur. Enter'a basılmaz. */
export function writeValue(el: HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement, value: string): void {
  try { (el as HTMLElement).focus({ preventScroll: true } as FocusOptions); } catch { /* yok */ }
  const set = protoSetter(el, "value");
  if (set) set.call(el, value); else (el as any).value = value;
  fire(el, "input");
  fire(el, "change");
  fire(el, "blur");
  fire(el, "focusout");
}

export function writeFiles(input: HTMLInputElement, files: File[]): boolean {
  const W = (input.ownerDocument.defaultView || window) as any;
  if (typeof W.DataTransfer !== "function") return false;
  try {
    const dt = new W.DataTransfer();
    for (const f of files) dt.items.add(f);
    input.files = dt.files;
    fire(input, "input");
    fire(input, "change");
    return !!input.files && input.files.length === files.length;
  } catch {
    return false;
  }
}

const MARK = "data-tph-missing";
export function markMissing(el: Element | null) {
  if (!el || el.hasAttribute(MARK)) return;
  const he = el as HTMLElement;
  el.setAttribute(MARK, he.style.outline || "");
  // outline düzeni bozmaz (kutu modeline girmez).
  he.style.outline = "2px solid #f5c400";
  he.style.outlineOffset = "1px";
}
export function unmark(el: Element | null) {
  if (!el || !el.hasAttribute(MARK)) return;
  const he = el as HTMLElement;
  he.style.outline = el.getAttribute(MARK) || "";
  he.style.outlineOffset = "";
  el.removeAttribute(MARK);
}

export function buttonText(el: Element): string {
  const v = el.tagName === "INPUT" ? (el as HTMLInputElement).value : textOf(el);
  return ((v || "") + " " + (el.getAttribute("aria-label") || "")).trim();
}
