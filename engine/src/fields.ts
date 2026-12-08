import { buttonText, byId, deepAll, isRenderedLoose, isVisible, parentOf } from "./dom";
import { classifyButton, type ButtonKind } from "./rules";
import { norm, textOf } from "./text";

export type FieldType = "text" | "email" | "tel" | "url" | "number" | "textarea" | "select" | "radio" | "checkbox" | "file" | "date";

export interface Field {
  key: string;
  type: FieldType;
  el: HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement;
  group?: HTMLInputElement[]; // radio grubu
  /** Özel açılır liste (react-select, ARIA combobox): dışarıya "select" olarak gider. */
  combo?: boolean;
  /** Evet/Hayır gibi buton grubu (aria-pressed, role=radio): dışarıya "radio" olarak gider. */
  buttons?: HTMLElement[];
  label: string;
  name: string;
  id: string;
  placeholder: string;
  aria: string;
  autocomplete: string;
  context: string;
  required: boolean;
  options?: string[];
  accept?: string;
  markEl: Element;
}

export interface Button { el: HTMLElement; text: string; kind: ButtonKind }

export interface Scan {
  scope: Element;
  scoped: boolean;
  fields: Field[];
  buttons: Button[];
  present: boolean;
  step: { current: number | null; total: number | null; stepped: boolean };
}

const keyOf = new WeakMap<Element, string>();
let keySeq = 0;
function fieldKey(el: Element): string {
  let k = keyOf.get(el);
  if (!k) {
    const base = (el.getAttribute("name") || el.id || "").replace(/[^\w\-[\].:]/g, "").slice(0, 60);
    k = `f${keySeq++}` + (base ? ":" + base : "");
    keyOf.set(el, k);
    el.setAttribute("data-tph-key", k);
  }
  return k;
}

const SKIP_TAGS = new Set(["SELECT", "OPTION", "SCRIPT", "STYLE", "INPUT", "TEXTAREA", "BUTTON", "TEMPLATE", "SVG", "UL"]);
function hiddenNode(n: Element): boolean {
  if (SKIP_TAGS.has(n.tagName.toUpperCase())) return true;
  if ((n as HTMLElement).hidden || n.getAttribute("aria-hidden") === "true" || n.getAttribute("role") === "listbox") return true;
  const st = (n as HTMLElement).style;
  if (st && (st.display === "none" || st.visibility === "hidden")) return true;
  try {
    const cs = (n.ownerDocument.defaultView || window).getComputedStyle(n);
    if (cs.display === "none" || cs.visibility === "hidden") return true;
  } catch { /* yok */ }
  return false;
}
/** Görünür metin: gizli alt öğeler (açılır listeler, hata kutuları) etikete karışmasın. */
export function cleanLabel(el: Element): string {
  const out: string[] = [];
  const walk = (n: Node, depth: number) => {
    if (depth > 12) return;
    for (const c of Array.from(n.childNodes)) {
      if (c.nodeType === 3) out.push(c.nodeValue || "");
      else if (c.nodeType === 1 && !hiddenNode(c as Element)) walk(c, depth + 1);
    }
  };
  walk(el, 0);
  return out.join(" ").replace(/\s+/g, " ").trim();
}

/** Dışarı giden etiket: zorunluluk işaretleri ve yinelenen yarı atılır. */
export function tidyLabel(l: string): string {
  let t = l.replace(/[*✱]/g, " ").replace(/\((optional|isteğe bağlı|İsteğe Bağlı|required|zorunlu)\)/gi, " ").replace(/\s+/g, " ").trim();
  const w = t.split(" ");
  if (w.length % 2 === 0 && w.length > 0) {
    const h = w.length / 2;
    if (w.slice(0, h).join(" ").toLowerCase() === w.slice(h).join(" ").toLowerCase()) t = w.slice(0, h).join(" ");
  }
  return t;
}

function byIds(ctx: Node, ids: string | null): string {
  if (!ids) return "";
  return ids.split(/\s+/).map((id) => byId(ctx, id)).filter(Boolean).map((n) => cleanLabel(n!)).join(" ").trim();
}

function labelsOf(el: HTMLElement): string {
  const out: string[] = [];
  const labels = (el as HTMLInputElement).labels;
  if (labels) for (const l of Array.from(labels)) out.push(cleanLabel(l));
  if (!out.length && el.id) {
    const root = el.getRootNode() as Document | ShadowRoot;
    const l = (root as ParentNode).querySelector ? (root as ParentNode).querySelector(`label[for="${CSS.escape(el.id)}"]`) : null;
    if (l) out.push(cleanLabel(l));
  }
  const wrap = el.closest("label");
  if (wrap && !out.length) out.push(cleanLabel(wrap));
  const by = byIds(el, el.getAttribute("aria-labelledby"));
  if (by) out.push(by);
  return Array.from(new Set(out.filter(Boolean))).join(" ").trim();
}

function contextText(el: Element, scope: Element): string {
  let n = parentOf(el);
  let out = "";
  for (let i = 0; i < 4 && n && n !== scope; i++, n = parentOf(n)) {
    const t = cleanLabel(n);
    if (t && t.length < 300) out = t;
    if (n.tagName === "FIELDSET" || n.tagName === "LABEL") break;
    if (out) break;
  }
  return out;
}

function legendOf(el: Element): string {
  const fs = el.closest("fieldset");
  if (fs) {
    const lg = fs.querySelector("legend");
    if (lg) return cleanLabel(lg);
  }
  const rg = el.closest("[role=radiogroup],[role=group]");
  if (rg) {
    const by = byIds(el, rg.getAttribute("aria-labelledby"));
    return by || rg.getAttribute("aria-label") || "";
  }
  return "";
}

const GENERIC_FILE = /^(attach|upload|choose file|browse|select file|dosya sec|dosya yukle|gozat|yukle|ekle|attach file)\b/;

/** Dosya alanının başlığı ("Attach" yerine "Resume/CV"). */
function fileHeading(el: Element, scope: Element): string {
  let n: Element | null = parentOf(el);
  for (let i = 0; i < 5 && n && n !== scope; i++, n = parentOf(n)) {
    for (const h of Array.from(n.querySelectorAll('label, legend, [class*="label"], [id*="label"], h3, h4'))) {
      const t = cleanLabel(h);
      if (t && t.length < 80 && !GENERIC_FILE.test(norm(t)) && !/enter manually|elle gir/i.test(t)) return t;
    }
  }
  return "";
}

/** Sarı işaret için görünür kontrol kapsayıcısı (react-select control) ya da combobox'un kendisi. */
function comboBox(el: Element): Element {
  let n: Element | null = el;
  for (let i = 0; i < 6 && n; i++, n = parentOf(n)) {
    if (/(^|\s)[\w-]*(__control|-control)(\s|$)/.test((n as HTMLElement).className || "")) return n;
  }
  return el;
}

function isComboEl(el: Element): boolean {
  return el.getAttribute("role") === "combobox" && el.tagName !== "SELECT" && el.tagName !== "TEXTAREA";
}

function typeOf(el: Element): FieldType | null {
  const tag = el.tagName;
  if (tag === "TEXTAREA") return "textarea";
  if (isComboEl(el)) return "select";
  if (tag !== "INPUT" && tag !== "SELECT") return null;
  if (tag === "SELECT") return "select";
  const t = ((el as HTMLInputElement).type || "text").toLowerCase();
  if (["hidden", "submit", "button", "image", "reset", "password", "range", "color", "search"].includes(t)) {
    return t === "password" ? ("text" as FieldType) : null;
  }
  if (t === "email" || t === "tel" || t === "url" || t === "number" || t === "radio" || t === "checkbox" || t === "file") return t;
  if (t === "date" || t === "month") return "date";
  return "text";
}

function isRequired(el: Element, label: string): boolean {
  return (el as HTMLInputElement).required || el.getAttribute("aria-required") === "true" ||
    /\*\s*$|\*|\((required|zorunlu)\)/i.test(label);
}

function fillableCount(root: Element): number {
  let n = 0;
  for (const el of deepAll(root, "input,textarea,select,[role=combobox]")) {
    const t = ((el as HTMLInputElement).type || "").toLowerCase();
    if (el.tagName === "INPUT" && ["hidden", "checkbox", "submit", "button", "image", "reset", "search"].includes(t)) continue;
    if (t === "file" || t === "radio" ? isRenderedLoose(el) : isVisible(el)) n++;
  }
  return n;
}

export function pickScope(doc: Document, preferred?: Element | null): { scope: Element; scoped: boolean } {
  if (preferred && isVisible(preferred)) return { scope: preferred, scoped: true };
  const dialogs = deepAll(doc, "[role=dialog], dialog[open], [aria-modal=true]")
    .filter((d) => isVisible(d) && fillableCount(d) >= 2);
  if (dialogs.length) return { scope: dialogs[dialogs.length - 1], scoped: true };
  let best: Element | null = null;
  let n = 0;
  for (const f of deepAll(doc, "form")) {
    if (!isVisible(f)) continue;
    const c = fillableCount(f);
    if (c > n) { n = c; best = f; }
  }
  if (best && n >= 2) return { scope: best, scoped: true };
  return { scope: doc.body || doc.documentElement, scoped: false };
}

function commonParent(els: Element[]): Element | null {
  let p = els[0].parentElement;
  while (p && !els.every((e) => p!.contains(e))) p = p.parentElement;
  return p;
}

function stepInfo(scope: Element) {
  const box = scope.closest("[role=dialog],dialog") || scope.parentElement || scope;
  const txt = cleanLabel(box);
  const m = /(?:ad[ıi]m|step)\s*(\d+)\s*(?:\/|of|-|\/)\s*(\d+)/i.exec(txt);
  if (m) return { current: +m[1], total: +m[2], stepped: true };
  const pb = box.querySelector("[role=progressbar]");
  if (pb && pb.getAttribute("aria-valuenow") !== null && pb.getAttribute("aria-valuemax") !== null) {
    // Yüzde gösteren çubuk (LinkedIn): adım numarası değil.
    if (+pb.getAttribute("aria-valuemax")! === 100) return { current: null, total: null, stepped: true };
    return { current: +pb.getAttribute("aria-valuenow")!, total: +pb.getAttribute("aria-valuemax")!, stepped: true };
  }
  const pr = box.querySelector("progress") as HTMLProgressElement | null;
  if (pr && pr.hasAttribute("value") && pr.max === 100) return { current: null, total: null, stepped: true };
  if (pr && pr.hasAttribute("value")) return { current: +pr.value, total: +pr.max, stepped: true };
  return { current: null, total: null, stepped: !!(pb || pr) };
}

export function scan(doc: Document, preferredScope?: Element | null): Scan {
  const { scope, scoped } = pickScope(doc, preferredScope);
  const fields: Field[] = [];
  const groups = new Map<string, HTMLInputElement[]>();
  const cbCount = new Map<string, number>();
  const bgroups = buttonGroups(scope);
  const inGroup = (el: Element) => bgroups.some((g) => g.box.contains(el));
  for (const c of deepAll(scope, "input[type=checkbox][name]")) {
    const n = c.getAttribute("name")!;
    cbCount.set(n, (cbCount.get(n) || 0) + 1);
  }
  for (const node of deepAll(scope, "input,textarea,select,[role=combobox]")) {
    const el = node as HTMLInputElement;
    const type = typeOf(el);
    if (!type) continue;
    if (el.closest("[aria-hidden=true]")) continue; // bal küpü / gizli kopya
    if (el.getAttribute("aria-disabled") === "true") continue;
    if ((type === "checkbox" || type === "radio") && inGroup(el)) continue; // buton grubunun gizli kopyası (Ashby)
    if (type === "file" && /autofill|parse/i.test((el.closest("[class]")?.className || "") + " " + labelsOf(el) + " " + (el.parentElement?.textContent || "").slice(0, 80))) continue;
    if (type === "file") { if (!isRenderedLoose(el) || el.disabled) continue; }
    else if (type === "radio" || type === "checkbox") { if (!isRenderedLoose(el) || el.disabled) continue; }
    else if (!isVisible(el) || el.disabled || (el as HTMLInputElement).readOnly) continue;
    let groupKey = "";
    if (type === "radio" || (type === "checkbox" && el.name && cbCount.get(el.name)! > 1)) {
      groupKey = type + ":" + (el.name || (el.closest("fieldset,[role=radiogroup]") ? "fs" + fieldKey(el.closest("fieldset,[role=radiogroup]")!) : fieldKey(el)));
      if (!groups.has(groupKey)) groups.set(groupKey, []);
      groups.get(groupKey)!.push(el);
      if (groups.get(groupKey)!.length > 1) continue;
    }
    const isPwd = (el.type || "").toLowerCase() === "password";
    let label = labelsOf(el);
    const aria = el.getAttribute("aria-label") || "";
    const legend = type === "radio" || type === "checkbox" ? legendOf(el) : "";
    if (groupKey) label = legend || "";
    const context = contextText(el, scope);
    const f: Field = {
      key: fieldKey(el), type: isPwd ? "text" : type, el, label: "", name: el.getAttribute("name") || "", id: el.id || "",
      placeholder: el.getAttribute("placeholder") || "", aria, autocomplete: el.getAttribute("autocomplete") || "",
      context, required: false, markEl: el,
    };
    (f as any).password = isPwd;
    (f as any).groupKey = groupKey;
    // Özel açılır listeler (react-select, ARIA combobox): safe.ts combobox yoluyla seçilir.
    f.combo = isComboEl(el);
    (f as any).combo = f.combo;
    if (f.combo) f.markEl = comboBox(el);
    if (type === "checkbox" && legend && !label) label = legend;
    const raw = label || aria || legend || f.placeholder || "";
    f.required = isRequired(el, raw);
    f.label = tidyLabel(raw || context || f.name || "").slice(0, 300);
    if (type === "select" && !f.combo) {
      f.options = Array.from((el as unknown as HTMLSelectElement).options).map((o) => (o.label || o.text || "").trim()).filter(Boolean);
    }
    if (type === "file") {
      f.accept = el.getAttribute("accept") || "";
      if (!f.label || GENERIC_FILE.test(norm(f.label))) f.label = tidyLabel(fileHeading(el, scope) || f.label);
    }
    fields.push(f);
  }
  // Radio ve çoklu onay kutusu grupları: seçenekler ve işaret kutusu.
  for (const f of fields) {
    const gk = (f as any).groupKey as string;
    if (!gk) continue;
    const g = groups.get(gk)!;
    f.group = g;
    f.options = g.map((r) => tidyLabel(labelsOf(r)) || r.value);
    const box = g[0].closest("fieldset,[role=radiogroup],[role=group]") || commonParent(g) || g[0];
    f.markEl = box;
    if (!f.label) {
      const ctx = contextText(box, scope);
      f.required = f.required || isRequired(g[0], ctx);
      f.label = tidyLabel(ctx) || f.name;
    }
    f.required = f.required || g.some((r) => r.required || r.getAttribute("aria-required") === "true");
  }
  for (const g of bgroups) {
    const f: Field = {
      key: fieldKey(g.box), type: "radio", el: g.box as any, label: tidyLabel(g.label).slice(0, 300), name: "", id: g.box.id || "",
      placeholder: "", aria: g.box.getAttribute("aria-label") || "", autocomplete: "", context: g.label,
      required: g.required, markEl: g.box, buttons: g.buttons, options: g.buttons.map((b) => buttonText(b)),
    };
    fields.push(f);
  }
  const buttons: Button[] = [];
  for (const b of deepAll(scope, "button, input[type=submit], input[type=button], [role=button]")) {
    if (!isVisible(b) || (b as HTMLButtonElement).disabled) continue;
    const text = buttonText(b);
    buttons.push({ el: b as HTMLElement, text, kind: classifyButton(text) });
  }
  const fillable = fields.filter((f) => f.type !== "file" && f.type !== "checkbox");
  const present = fillable.length >= 2 || fields.some((f) => f.type === "file") || (scoped && fillable.length >= 1);
  return { scope, scoped, fields, buttons, present, step: stepInfo(scope) };
}

const YESNO = /^(yes|no|evet|hayir|true|false|var|yok|maybe|belki|not sure|emin degilim|prefer not to say)$/;

function isPressable(b: Element): boolean {
  return b.hasAttribute("aria-pressed") || b.getAttribute("role") === "radio" || b.hasAttribute("aria-checked");
}

export function isPressed(b: Element): boolean {
  return b.getAttribute("aria-pressed") === "true" || b.getAttribute("aria-checked") === "true" ||
    /(^|[\s_-])(selected|active|checked|is-selected|pressed)($|[\s_-])/i.test((b as HTMLElement).className || "");
}

/**
 * Evet/Hayır gibi buton grupları: aynı kapsayıcıda 2-4 buton (aria-pressed, role=radio ya da evet/hayır metinleri),
 * hiçbiri gönderim/ileri kelimesi değil.
 */
function buttonGroups(scope: Element): { box: Element; buttons: HTMLElement[]; label: string; required: boolean }[] {
  const byParent = new Map<Element, HTMLElement[]>();
  for (const b of deepAll(scope, "button, [role=radio], [aria-pressed]")) {
    if (b.tagName === "INPUT" || !isVisible(b) || b.closest("[role=listbox],[role=combobox]")) continue;
    const p = parentOf(b);
    if (!p) continue;
    if (!byParent.has(p)) byParent.set(p, []);
    byParent.get(p)!.push(b as HTMLElement);
  }
  const out: { box: Element; buttons: HTMLElement[]; label: string; required: boolean }[] = [];
  for (const [box, bs] of byParent) {
    if (bs.length < 2 || bs.length > 4) continue;
    const texts = bs.map((b) => buttonText(b));
    if (texts.some((t) => !t || t.length > 30 || classifyButton(t) !== "other")) continue;
    if (!(bs.every(isPressable) || texts.every((t) => YESNO.test(norm(t))))) continue;
    let label = "";
    let required = false;
    let n: Element | null = box;
    const rg = box.getAttribute("role") === "radiogroup" ? byIds(box, box.getAttribute("aria-labelledby")) || box.getAttribute("aria-label") : "";
    if (rg) label = rg;
    for (let i = 0; i < 4 && n && n !== scope && !label; i++) {
      n = parentOf(n);
      if (!n) break;
      const h = Array.from(n.querySelectorAll("label, legend, [class*=title], [class*=heading], [class*=question]")).find((x) => !x.contains(box) && !box.contains(x) && cleanLabel(x));
      if (h) { label = cleanLabel(h); required = /required/i.test((h as HTMLElement).className || "") || /\*/.test(h.textContent || ""); }
    }
    if (!label) label = contextText(box, scope);
    if (!label) continue;
    out.push({ box, buttons: bs, label, required });
  }
  return out;
}

const PLACEHOLDER_RX = /^(select|seciniz|secin|choose|lutfen|please|search|ara|--|-)/;

/** react-select / ARIA combobox'un görünen seçili değeri. */
export function comboValue(el: Element): string {
  let n: Element | null = el;
  for (let i = 0; i < 6 && n; i++) {
    n = parentOf(n);
    if (!n) break;
    const sv = n.querySelector('[class*="singleValue"],[class*="single-value"],[class*="multiValue__label"],[class*="multi-value__label"]');
    if (sv) return (sv.textContent || "").trim();
    if (n.querySelector('[class*="placeholder"]') && n.querySelector('[class*="control"],[class*="Control"]')) return "";
  }
  if (el.tagName === "INPUT") return "";
  const t = (el.textContent || "").replace(/\s+/g, " ").trim();
  return PLACEHOLDER_RX.test(norm(t)) ? "" : t;
}

export function fieldValue(f: Field): string {
  if (f.buttons) {
    const b = f.buttons.find(isPressed);
    return b ? buttonText(b) : "";
  }
  if (f.combo) return comboValue(f.el);
  if (f.type === "radio") {
    const r = (f.group || []).find((x) => x.checked);
    return r ? (f.options![(f.group || []).indexOf(r)] || r.value) : "";
  }
  if (f.type === "checkbox") return (f.el as HTMLInputElement).checked ? "on" : "";
  if (f.type === "file") {
    const fl = (f.el as HTMLInputElement).files;
    return fl && fl.length ? Array.from(fl).map((x) => x.name).join(",") : "";
  }
  if (f.type === "select") {
    const s = f.el as HTMLSelectElement;
    const o = s.selectedIndex >= 0 ? s.options[s.selectedIndex] : null;
    if (!s.value || !o) return "";
    if (/^(select|seciniz|choose|lutfen|please select|--)/.test(norm(o.text)) && s.selectedIndex === 0) return "";
    return (o.label || o.text || "").trim();
  }
  return (f.el as HTMLInputElement).value || "";
}

export function describe(f: Field) {
  const d: Record<string, unknown> = { key: f.key, label: f.label, type: f.type, required: f.required };
  if (f.options && f.options.length) d.options = f.options.slice(0, 100);
  return d;
}
