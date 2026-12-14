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
 * - İki istisna: `easyApplySubmit` (LinkedIn Easy Apply, onay nesnesi + hash + süre + değişmemişlik + tek kullanım)
 *   ve `batchSubmit` (toplu başvuru: parti onayı + auto_submit + süre + form tamam + karma + tek kullanım,
 *   yalnız formun kendi gönder butonu; LinkedIn dışı).
 */
import { buttonText } from "./dom";
import { classifyButton, isMarketing, isOpenButton, isProfileSave, isSensitive } from "./rules";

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

function key(el: Element, k: string, type = "keydown") {
  const W = win(el);
  const code = ({ ArrowDown: 40, Escape: 27 } as Record<string, number>)[k] || 0;
  el.dispatchEvent(new W.KeyboardEvent(type, { key: k, code: k, keyCode: code, which: code, bubbles: true, cancelable: true, composed: true }));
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
  // react-select: odak + açılış mousedown'da; bazı sarmalayıcılar (Greenhouse job-boards) menüyü üst öğenin
  // onMouseUp'ında açar: mouseup de gönderilir (click yok).
  if (ctl && attempt === 0) { mouse(ctl, "mousedown"); mouse(ctl, "mouseup"); return; }
  if (el.tagName === "INPUT") {
    try { el.focus({ preventScroll: true } as FocusOptions); } catch { /* yok */ }
    key(el, "ArrowDown");
    key(el, "ArrowDown", "keyup"); // sarmalayıcı onKeyUp ile açıyor olabilir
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

export interface BatchOptions { id: string; auto_submit: boolean; expires_at: string | number; token: string; approved_at?: string }
export interface BatchRequest { batch_id: string; job_id: string | number; token: string }
export interface BatchGate {
  /** fill.options.batch; yoksa toplu gönderim yok. */
  batch: BatchOptions | null;
  /** LinkedIn: yalnız Easy Apply yolu. */
  linkedin: boolean;
  /** Son adımda mı (gönderim butonu görünür, ileri yok). */
  final: boolean;
  /** Son doldurmada form tamamken alınan sayfa karması. */
  readyHash: string | null;
  /** Son fill'den sonra motor dışı input/change oldu. */
  dirty: boolean;
  used: boolean;
  recompute(): string;
  complete(): { ok: boolean; blockers: string[] };
  /** Formun kendisi (<form>) ya da kapsamlı form kutusu (modal); kapsam yoksa null. */
  container(): Element | null;
  /** Taramadaki gönderim kelimeli butonlar. */
  submitButtons(): HTMLElement[];
}

/**
 * Toplu başvuruda gönderim: tek fonksiyon. Kullanıcının parti onayı (batch) + auto_submit + süre + form tamam +
 * son fill'den sonra değişmemişlik (karma) + tek kullanım. Yalnız formun kendi tek gönder butonuna basar
 * (form gönderici ise formun yerel gönderimi ile, doğrulama dahil); başka hiçbir buton yok.
 * Dönüş: null = gönderildi, aksi neden.
 */
export function batchSubmit(req: BatchRequest, gate: BatchGate, now = Date.now()): string | null {
  if (gate.linkedin) return "linkedin_easy_apply_only";
  if (!gate.batch) return "no_batch";
  if (gate.used) return "token"; // tek kullanım
  if (!req || !req.batch_id || req.job_id === undefined || req.job_id === null || req.job_id === "" || !req.token) return "bad_request";
  if (String(req.batch_id) !== String(gate.batch.id)) return "batch_mismatch";
  if (!gate.batch.token || String(req.token) !== String(gate.batch.token)) return "token";
  if (gate.batch.auto_submit !== true) return "auto_submit_off";
  const exp = expiresMs(gate.batch.expires_at);
  if (!isFinite(exp) || exp <= now) return "expired";
  if (gate.dirty) return "changed";
  if (!gate.final) return "not_final_step";
  if (!gate.complete().ok) return "incomplete";
  if (!gate.readyHash) return "not_ready";
  if (gate.recompute() !== gate.readyHash) return "changed";
  const box = gate.container();
  if (!box) return "no_form";
  const own = (b: HTMLElement) => {
    if (!b.isConnected || (b as HTMLButtonElement).disabled || b.tagName === "A") return false;
    const f = (b as HTMLButtonElement).form;
    if (box.tagName === "FORM") return f ? f === box : box.contains(b);
    return box.contains(b);
  };
  const cands = gate.submitButtons().filter((b) => {
    const t = buttonText(b);
    return own(b) && classifyButton(t) === "submit" && !isOpenButton(t);
  });
  if (cands.length === 0) return "no_submit_button";
  if (cands.length > 1) return "ambiguous_submit";
  const btn = cands[0];
  const form = (btn as HTMLButtonElement).form || (box.tagName === "FORM" ? (box as HTMLFormElement) : null);
  const native = !!form && isFormSubmitter(btn) && (btn as HTMLButtonElement).form === form;
  if (native && typeof form!.checkValidity === "function" && !form!.checkValidity()) return "invalid_form";
  gate.used = true;
  if (native && typeof form!.requestSubmit === "function") form!.requestSubmit(btn);
  else btn.click();
  return null;
}

/**
 * Profil modu (`profileFill`) yazma kapısı: motor bu modda HİÇBİR öğeye tıklamaz, yalnız metin/dosya yazar.
 * Buton, gönderici, kaydet/paylaş/gönder kelimeli öğe, hassas alan (şifre/TC) ve onay kutusu reddedilir.
 * Dönüş: null = yazılabilir, aksi neden.
 */
export function checkProfileTarget(el: Element, label = ""): string | null {
  const tag = el.tagName;
  const t = ((el as HTMLInputElement).type || "").toLowerCase();
  if (tag === "BUTTON" || tag === "A" || el.getAttribute("role") === "button") return "button";
  if (tag === "INPUT" && ["submit", "button", "image", "reset"].includes(t)) return "button";
  if (tag === "INPUT" && (t === "checkbox" || t === "radio")) return "choice";
  if (tag !== "INPUT" && tag !== "TEXTAREA" && tag !== "SELECT" && !(el as HTMLElement).isContentEditable) return "not_field";
  const he = el as HTMLInputElement;
  if (he.disabled || he.readOnly) return "readonly";
  if (isSensitive({ type: t, name: he.name, id: he.id, label, placeholder: he.placeholder, autocomplete: he.autocomplete, aria: el.getAttribute("aria-label") || "" })) return "sensitive";
  return null;
}

/** Profil modunda tıklama yok: kaydet/gönder kelimeli buton da dahil her istek reddedilir. */
export function profileClick(el: HTMLElement): never {
  const text = buttonText(el);
  throw new UnsafeAction(isProfileSave(text) ? `Profil modunda kaydet/gönder butonuna basılmaz: ${text.slice(0, 40)}` : "Profil modunda tıklama yok.");
}
