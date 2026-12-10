/**
 * Sayfada tıklama üreten TEK dosya. `.click(`, `requestSubmit`, `.submit(` ve click olayı üretimi yalnız
 * burada geçer (test/static.test.ts denetler).
 *
 * Kurallar (ayarla gevşetilemez):
 * - Gönderim kelimeli (SUBMIT_WORDS) buton tıklanmaz. İleri (NEXT_WORDS) butonları tıklanabilir.
 *   Bilinmeyen buton tıklanmaz.
 * - Form gönderici "ileri" butonu yalnız adım göstergesi olan formda ve son adımda değilken tıklanır.
 * - Açılır liste yolu (`openCombo`, `pickOption`, `closeCombo`): yalnız role=combobox / role=option ya da react-select
 *   yapısı; gönderim kelimesi yok, form gönderici yok, tıklama sırasında form gönderimi engellenir.
 * - Buton grubu yolu (`pressChoice`): Evet/Hayır gibi 2-4 butonluk grup; gönderim/ileri kelimesi yok.
 * - Tek istisna `easyApplySubmit`: LinkedIn Easy Apply, onay nesnesi + hash + süre + değişmemişlik + tek kullanım.
 */
import { buttonText } from "./dom";
import { classifyButton, isMarketing } from "./rules";

export class UnsafeAction extends Error {}

function isFormSubmitter(el: HTMLElement): boolean {
  const form = (el as HTMLButtonElement).form || el.closest("form");
  if (!form) return false;
  const t = (el.getAttribute("type") || "").toLowerCase();
  if (el.tagName === "BUTTON") return t === "" || t === "submit";
  if (el.tagName === "INPUT") return t === "submit" || t === "image";
  return false;
}

export interface StepMeta { stepped: boolean; current: number | null; total: number | null }

/** Tıklama yasaksa nedenini döner (saf). */
export function checkNext(el: HTMLElement, step: StepMeta): string | null {
  const text = buttonText(el);
  const kind = classifyButton(text);
  if (kind !== "next") return `İleri butonu değil (${kind}): ${text.slice(0, 40)}`;
  if (isFormSubmitter(el)) {
    if (!step.stepped) return "Form gönderici ileri butonu adım göstergesi olmayan formda tıklanmaz.";
    if (step.current !== null && step.total !== null && step.current >= step.total) return "Son adımda form gönderici tıklanmaz.";
  }
  return null;
}

export function clickNext(el: HTMLElement, step: StepMeta): void {
  const reason = checkNext(el, step);
  if (reason) throw new UnsafeAction(reason);
  el.click();
}

/** Onay kutusu / radio seçimi (React tıklama ile dinlediği için gerçek click). Gönderici ya da pazarlama işaretleme reddedilir. */
export function toggleChoice(el: HTMLInputElement, want: boolean, labelText: string): void {
  const t = (el.type || "").toLowerCase();
  if (t !== "checkbox" && t !== "radio") throw new UnsafeAction("Onay kutusu değil.");
  if (want && t === "checkbox" && isMarketing(labelText + " " + el.name + " " + el.id)) {
    throw new UnsafeAction("Pazarlama/bülten onayı işaretlenmez.");
  }
  if (el.checked === want) return;
  el.click();
  if (el.checked !== want) {
    // Bazı çatılar click'i yutar: yerel setter + change.
    el.checked = want;
    el.dispatchEvent(new Event("change", { bubbles: true }));
  }
}

function win(el: Element): any { return el.ownerDocument.defaultView || window; }

/** Tıklama sırasında oluşabilecek form gönderimini pencere düzeyinde (en önce) iptal eder. */
function guardedClick(el: HTMLElement): void {
  const w = win(el);
  const block = (e: Event) => { e.preventDefault(); e.stopImmediatePropagation(); };
  w.addEventListener("submit", block, true);
  try { el.click(); } finally { w.removeEventListener("submit", block, true); }
}

function mouse(el: Element, type: string) {
  const W = win(el);
  el.dispatchEvent(new W.MouseEvent(type, { bubbles: true, cancelable: true, composed: true, button: 0, view: W }));
}

function key(el: Element, k: string) {
  const W = win(el);
  const code = ({ ArrowDown: 40, Escape: 27 } as Record<string, number>)[k] || 0;
  el.dispatchEvent(new W.KeyboardEvent("keydown", { key: k, code: k, keyCode: code, which: code, bubbles: true, cancelable: true, composed: true }));
}

function reactSelectControl(el: Element): Element | null {
  let n: Element | null = el;
  for (let i = 0; i < 5 && n; i++, n = n.parentElement) {
    if (/(^|\s)[\w-]*(__control|-control)(\s|$)/.test((n as HTMLElement).className || "")) return n;
  }
  return null;
}

function assertNotSubmit(el: HTMLElement, what: string) {
  if (isFormSubmitter(el)) throw new UnsafeAction(`${what}: form gönderici.`);
  if (classifyButton(buttonText(el)) === "submit") throw new UnsafeAction(`${what}: gönderim kelimesi.`);
}

/** Açılır listeyi açar: yalnız role=combobox ya da react-select kontrolü. */
export function openCombo(el: HTMLElement, attempt = 0): void {
  if (el.getAttribute("role") !== "combobox" && !reactSelectControl(el)) throw new UnsafeAction("Açılır liste değil.");
  const ctl = reactSelectControl(el);
  if (el.tagName !== "INPUT") assertNotSubmit(el, "Açılır liste");
  if (ctl && attempt === 0) { mouse(ctl, "mousedown"); return; } // react-select: odak + açılış kendi içinde
  if (el.tagName === "INPUT") {
    try { el.focus({ preventScroll: true } as FocusOptions); } catch { /* yok */ }
    key(el, "ArrowDown");
    return;
  }
  mouse(el, "mousedown");
  mouse(el, "mouseup");
  if (el.getAttribute("aria-expanded") !== "true") guardedClick(el);
}

/** Seçeneği seçer: yalnız role=option ya da react-select seçeneği. */
export function pickOption(opt: HTMLElement): void {
  const isOpt = opt.getAttribute("role") === "option" || /(__option|-option)(\s|$|-)/.test(opt.className || "");
  if (!isOpt) throw new UnsafeAction("Seçenek değil.");
  if (opt.querySelector("button, input[type=submit]")) throw new UnsafeAction("Seçenek içinde buton var.");
  assertNotSubmit(opt, "Seçenek");
  mouse(opt, "mousedown");
  mouse(opt, "mouseup");
  guardedClick(opt);
}

export function closeCombo(el: HTMLElement, hard = false): void {
  if (el.getAttribute("role") !== "combobox" && !reactSelectControl(el)) return;
  key(el, "Escape");
  // Aç/kapa butonlu ARIA combobox Escape'i yok sayabilir: açık kaldıysa aynı butona bir kez daha bas.
  if (hard && el.tagName !== "INPUT" && el.getAttribute("role") === "combobox" && el.getAttribute("aria-expanded") === "true") {
    assertNotSubmit(el, "Açılır liste");
    guardedClick(el);
  }
}

/** Evet/Hayır buton grubunda bir seçeneğe basar. Gönderim/ileri kelimeli ya da form gönderici olmayan, grup üyesi buton. */
export function pressChoice(btn: HTMLElement, group: HTMLElement[]): void {
  if (!group.includes(btn) || group.length < 2 || group.length > 4) throw new UnsafeAction("Buton grubu üyesi değil.");
  const kind = classifyButton(buttonText(btn));
  if (kind !== "other") throw new UnsafeAction(`Buton grubu seçeneği değil (${kind}).`);
  if (btn.tagName === "INPUT") throw new UnsafeAction("Girdi öğesi.");
  guardedClick(btn); // tipsiz <button> form içinde gönderici olabilir: gönderim engellenir
}

export interface EasyApplyApproval { approval_id: string; snapshot_hash: string; expires_at: string | number }
export interface EasyApplyGate {
  enabled: boolean;
  readyHash: string | null;
  dirty: boolean;
  used: boolean;
  recompute(): string;
  submitButton(): HTMLElement | null;
}

export function expiresMs(v: string | number): number {
  if (typeof v === "number") return v < 1e12 ? v * 1000 : v;
  if (/^\d+(\.\d+)?$/.test(v)) return expiresMs(Number(v));
  return Date.parse(v);
}

/** LinkedIn Easy Apply son gönderimi: tek fonksiyon, onay nesnesi ister. Dönüş: null = tıklandı, aksi neden. */
export function easyApplySubmit(approval: EasyApplyApproval, gate: EasyApplyGate, now = Date.now()): string | null {
  if (!gate.enabled) return "mode_off";
  if (gate.used) return "already_used";
  if (!approval || !approval.approval_id || !approval.snapshot_hash) return "bad_approval";
  const exp = expiresMs(approval.expires_at);
  if (!isFinite(exp) || exp <= now) return "expired";
  if (!gate.readyHash) return "not_ready";
  if (gate.dirty) return "changed";
  if (approval.snapshot_hash !== gate.readyHash) return "hash_mismatch";
  if (gate.recompute() !== gate.readyHash) return "hash_mismatch";
  const btn = gate.submitButton();
  if (!btn) return "no_submit_button";
  if (classifyButton(buttonText(btn)) !== "submit") return "no_submit_button";
  gate.used = true;
  btn.click();
  return null;
}
