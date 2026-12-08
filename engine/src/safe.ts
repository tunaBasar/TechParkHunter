/**
 * Sayfada tıklama üreten TEK dosya. `.click(`, `requestSubmit`, `.submit(` ve click olayı üretimi yalnız
 * burada geçer (test/static.test.ts denetler).
 *
 * Kurallar (ayarla gevşetilemez):
 * - Gönderim kelimeli (SUBMIT_WORDS) buton tıklanmaz. İleri (NEXT_WORDS) butonları tıklanabilir.
 *   Bilinmeyen buton tıklanmaz.
 * - Form gönderici "ileri" butonu yalnız adım göstergesi olan formda ve son adımda değilken tıklanır.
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
