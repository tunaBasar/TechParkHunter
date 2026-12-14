import { ADAPTERS, detectAdapter, type Adapter } from "./adapters/index";
import { AnswerBook, localize, matchOption, matchOptionStrict } from "./answers";
import { byId, deepAll, isVisible, markMissing, unmark, writeFiles, writeValue } from "./dom";
import { describe, fieldValue, isPressed, scan, type Field, type Scan } from "./fields";
import { isEeo, isMarketing, isOpenButton, isSensitive, isSuccessText, matchKey } from "./rules";
import { batchSubmit, clickNext, closeCombo, easyApplySubmit, openCombo, pickOption, pressChoice, toggleChoice, UnsafeAction, type BatchGate, type BatchOptions, type EasyApplyApproval, type EasyApplyGate } from "./safe";
import { computeComplete, type Complete } from "./complete";
import { canonicalJson, sha256 } from "./sha256";
import { norm, textOf } from "./text";
import type { Transport } from "./transport";

export const PROTOCOL_VERSION = 1;
const MAX_STEPS = 12;
const USER_QUIET_MS = 5000;
const MAX_QUESTIONS = 30;
/** Sayfa (motor örneği) başına en çok cevap isteği: yapay zeka kotası döngüye girmesin. */
const MAX_ANSWER_REQUESTS = 2;
/** Bir alana motorun yeniden yazma hakkı (React değeri geri alırsa). */
const MAX_WRITES_PER_FIELD = 3;

import { acceptsFile, specToFile, type FileSpec } from "./files";
import { profileFill } from "./profile";
export type { FileSpec };
export interface FillCtx {
  profile: Record<string, string>;
  packet: { lang?: string; cover_letter?: string; answers?: { question?: string; answer?: string; key?: string }[] } | null;
  files: FileSpec[];
  saved_answers: { id?: unknown; question: string; value: string }[];
  options: { easy_apply: boolean; batch: BatchOptions | null };
}

type Source = "profile" | "saved" | "packet" | "server" | "page";
interface Seen { label: string; type: string; sensitive: boolean; engine?: string; initial: string; last: string }

const TEXTY = new Set(["text", "email", "tel", "url", "number", "textarea", "select", "radio", "date"]);
const SUCCESS_URL = /thank|confirm|success|submitted|complete|tesekkur|basari/i;

export interface EngineOptions {
  helloThrottleMs?: number;
  debounceMs?: number;
  /** Kullanıcı olayı mı? Varsayılan e.isTrusted (testler sahte dokunuş için değiştirir). */
  trusted?: (e: Event) => boolean;
}

export class Engine {
  readonly doc: Document;
  readonly win: Window;
  private t: Transport;
  private opts: Required<EngineOptions>;
  ctx: FillCtx | null = null;
  adapter: Adapter | null = null;
  private saved = new AnswerBook();
  private packetBook = new AnswerBook();
  private server = new Map<string, string | null>();
  private filled = new Map<string, { key: string; label: string; source: Source }>();
  private missing = new Map<string, Record<string, unknown>>();
  private skipped = new Map<string, { key: string; label: string; reason: string }>();
  private files = new Map<string, { key: string; kind: string; ok: boolean }>();
  private seen = new Map<string, Seen>();
  private asked = new Set<string>();
  /** Soru imzası (etiket+tür+seçenekler) -> cevap; alan yeniden çizilip anahtarı değişse de yeniden sorulmaz. */
  private askedSigs = new Set<string>();
  private answerBySig = new Map<string, string | null>();
  private sigByKey = new Map<string, string>();
  private answerRequests = 0;
  private queuedQuestions = new Map<string, Field>();
  private writes = new Map<string, number>();
  private waitingAnswers = false;
  private writing = 0;
  private lastHelloSig = "";
  private lastHelloAt = 0;
  private helloTimer: any = null;
  private debounce: any = null;
  private stepSigs: string[] = [];
  private stepValues = new Map<string, Record<string, string>>();
  private lastSig = "";
  private lastAdvanced = "";
  private advances = 0;
  private lastStepMsg = "";
  private formSeen = false;
  private submitted = false;
  private lastSubmitClick = 0;
  private lastUrl = "";
  private successAtLoad = false;
  private fileCache = new Map<string, File>();
  gate: EasyApplyGate;
  /** Toplu başvuru kapısı (safe.batchSubmit). */
  batchGate: BatchGate;
  /** Açılır liste işleri sırada (sonuç henüz kesin değil). */
  private pendingCombos = false;
  /** batch_submit sırasında gönderim gözlemi sonuçtan sonra gönderilir. */
  private holdObserved = false;
  private heldEvidence: string | null = null;
  private lastScan: Scan | null = null;
  private observer: MutationObserver | null = null;
  private observedRoots = new WeakSet<Node>();
  private comboBusy = false;
  private lastUserInput = 0;
  /** Kullanıcının son gerçek dokunuşu (pointerdown/touchstart/keydown, isTrusted). */
  private lastUserTouch = 0;
  private lastUserActiveSent = 0;
  /** Motorun kendi taşıdığı odak: yalnız bu öğe releaseFocus ile bırakılır. */
  private engineFocused: Element | null = null;
  private comboRetry: any = undefined;
  /** Kullanıcının dokunduğu/odakladığı alanlar: hiçbir geçiş bunlara yazmaz. */
  private userKeys = new Set<string>();
  private comboOptions = new Map<string, string[]>();
  private comboTried = new Map<string, string>();
  private comboAnswerRetry = new Set<string>();
  private pressTried = new Map<string, string>();
  private pressSource = new Map<string, Source>();
  /** Testler için: açılır liste işleri bitince çözülür. */
  idle: Promise<void> = Promise.resolve();

  constructor(win: Window, transport: Transport, opts: EngineOptions = {}) {
    this.win = win;
    this.doc = win.document;
    this.t = transport;
    this.opts = { helloThrottleMs: opts.helloThrottleMs ?? 1000, debounceMs: opts.debounceMs ?? 250, trusted: opts.trusted ?? ((e: Event) => e.isTrusted) };
    const self = this;
    this.gate = {
      enabled: false, readyHash: null, dirty: false, used: false,
      recompute: () => self.snapshotHash(true),
      submitButton: () => {
        const s = self.scanNow();
        const b = s.buttons.filter((x) => x.kind === "submit");
        return b.length ? b[b.length - 1].el : null;
      },
    };
    this.batchGate = {
      batch: null, linkedin: false, final: false, readyHash: null, dirty: false, used: false,
      recompute: () => self.batchHash(),
      complete: () => self.completeness(self.scanNow()),
      container: () => { const s = self.lastScan || self.scanNow(); return s.scoped ? s.scope : null; },
      submitButtons: () => (self.lastScan || self.scanNow()).buttons.filter((x) => x.kind === "submit").map((x) => x.el),
    };
    transport.onMessage((m) => this.handle(m));
  }

  // ---------- yaşam döngüsü ----------
  start() {
    const go = () => {
      this.lastUrl = this.win.location.href;
      this.successAtLoad = isSuccessText(textOf(this.doc.body));
      this.refresh(true);
      this.observe();
    };
    if (this.doc.readyState === "loading") this.doc.addEventListener("DOMContentLoaded", go, { once: true });
    else go();
    this.doc.addEventListener("submit", (e) => this.onSubmit(e), true);
    this.doc.addEventListener("click", (e) => this.onClick(e), true);
    const track = (e: Event) => this.onInput(e);
    this.doc.addEventListener("input", track, true);
    this.doc.addEventListener("change", track, true);
    const touch = (e: Event) => this.onUserTouch(e);
    for (const ev of ["pointerdown", "touchstart", "keydown"]) this.doc.addEventListener(ev, touch, true);
    this.doc.addEventListener("focusin", (e) => this.onFocusIn(e), true);
    this.win.addEventListener("popstate", () => this.checkUrl());
    this.win.addEventListener("hashchange", () => this.checkUrl());
  }

  private observe() {
    if (this.observer || !this.doc.documentElement) return;
    const MO = (this.win as any).MutationObserver as typeof MutationObserver;
    this.observer = new MO(() => {
      if (this.writing) return;
      clearTimeout(this.debounce);
      this.debounce = setTimeout(() => this.refresh(false), this.opts.debounceMs);
    });
    this.observer.observe(this.doc.documentElement, { childList: true, subtree: true, attributes: true, attributeFilter: ["class", "style", "hidden", "open", "aria-hidden", "aria-pressed", "aria-checked"] });
    this.watchShadowRoots();
  }

  /** DOM değişiminde: form tara, hello (en fazla saniyede bir), bağlam varsa doldur, gönderim izlerini denetle. */
  refresh(initial: boolean) {
    const s = this.scanNow();
    this.helloMaybe(s, initial);
    if (this.ctx && s.present) this.fillPass(s);
    else if (this.ctx && this.formSeen && s.buttons.length) this.stepLogic(s); // alanı olmayan son/özet adımı
    this.checkUrl();
    this.checkSuccess();
  }

  scanNow(): Scan {
    this.adapter = detectAdapter(this.doc, this.win.location.href);
    const pref = this.adapter?.scope?.(this.doc) ?? null;
    const s = scan(this.doc, pref);
    for (const f of s.fields) {
      if (f.combo && this.comboOptions.has(f.key)) f.options = this.comboOptions.get(f.key);
      this.remember(f);
    }
    this.watchShadowRoots();
    if (s.present) this.formSeen = true;
    this.lastScan = s;
    return s;
  }

  /** Açık shadow root'lar belge gözlemcisine görünmez: her birini ayrıca izle, olaylarını dinle. */
  private watchShadowRoots() {
    if (!this.observer) return;
    for (const host of deepAll(this.doc, "*")) {
      const sr = (host as any).shadowRoot as ShadowRoot | null;
      if (!sr || this.observedRoots.has(sr)) continue;
      this.observedRoots.add(sr);
      this.observer.observe(sr, { childList: true, subtree: true, attributes: true, attributeFilter: ["class", "style", "hidden", "open", "aria-hidden"] });
      sr.addEventListener("submit", (e) => this.onSubmit(e), true);
      sr.addEventListener("input", (e) => this.onInput(e), true);
      sr.addEventListener("change", (e) => this.onInput(e), true);
    }
  }

  private helloMaybe(s: Scan, force: boolean) {
    const links = s.present ? [] : this.openLinks();
    const sig = (this.adapter?.id || "") + "|" + (s.present ? s.fields.map((f) => f.key).join(",") : "-") + "|" + links.map((l) => l.href).join(",");
    if (!force && sig === this.lastHelloSig) return;
    const now = Date.now();
    const wait = this.lastHelloAt + this.opts.helloThrottleMs - now;
    if (!force && wait > 0) {
      clearTimeout(this.helloTimer);
      this.helloTimer = setTimeout(() => this.helloMaybe(this.scanNow(), false), wait + 5);
      return;
    }
    this.lastHelloSig = sig;
    this.lastHelloAt = now;
    this.send("hello", {
      frame: { url: this.win.location.href, top: this.isTop() },
      ats: this.adapter?.id ?? null,
      form: s.present ? {
        fields: s.fields.filter((f) => f.type !== "file" && !this.sensitive(f)).map(describe),
        file_inputs: s.fields.filter((f) => f.type === "file").map((f) => ({ key: f.key, label: f.label, accept: f.accept || "" })),
      } : null,
      ...(!s.present && links.length ? { open_links: links } : {}),
    });
  }

  /** Form yokken: başka sayfaya giden, metni OPEN_WORDS'e uyan görünür <a href> bağlantıları (en çok 3). Tıklanmaz. */
  private openLinks(): { text: string; href: string }[] {
    const here = new URL(this.win.location.href); here.hash = "";
    const out: { rank: number; text: string; href: string }[] = [];
    const seen = new Set<string>();
    for (const a of deepAll(this.win.document, "a[href]") as HTMLAnchorElement[]) {
      if (!isVisible(a)) continue;
      const raw = a.getAttribute("href") || "";
      let u: URL;
      try { u = new URL(raw, this.win.location.href); } catch { continue; }
      if (u.protocol !== "http:" && u.protocol !== "https:") continue;
      const target = new URL(u.href); target.hash = "";
      if (target.href === here.href || seen.has(u.href)) continue;
      if (/\/(log[-_]?in|sign[-_]?in|sign[-_]?up|register|session|users?\/(new|sign))\b/i.test(u.pathname)) continue; // kilit/giriş bağlantısı başvuru sayfası değil
      const text = (a.textContent || "").replace(/\s+/g, " ").trim().slice(0, 120);
      const aria = (a.getAttribute("aria-label") || "").trim();
      const cands = [text, aria].filter(Boolean);
      let rank = 9;
      for (const c of cands) {
        if (isOpenButton(c)) rank = Math.min(rank, 0);
        else if (/^(apply now|apply|başvur)$/.test(norm(c))) rank = Math.min(rank, 1);
      }
      if (rank === 9) continue;
      seen.add(u.href);
      out.push({ rank, text: text || aria, href: u.href });
    }
    return out.sort((x, y) => x.rank - y.rank).slice(0, 3).map(({ text, href }) => ({ text, href }));
  }

  private isTop() { try { return this.win.top === this.win; } catch { return false; } }

  private send(type: string, body: Record<string, unknown> = {}) {
    try { this.t.send({ type, ...body }); } catch { /* taşıyıcı hatası sayfayı bozmasın */ }
  }

  // ---------- host mesajları ----------
  handle(m: any) {
    try {
      if (!m || typeof m !== "object") return;
      if (m.type === "fill") this.onFill(m);
      else if (m.type === "answers") this.onAnswers(m);
      else if (m.type === "easy_apply_submit") this.onEasyApplySubmit(m);
      else if (m.type === "batch_submit") this.onBatchSubmit(m);
      else if (m.type === "profile_fill") this.onProfileFill(m);
    } catch (e: any) {
      this.send("error", { message: String(e && e.message || e).slice(0, 300) });
    }
  }

  /** Profil modu: tıklama yok, yalnız görünür alanlara yazma ve CV dosyası. Sonuç `profile_result`. */
  private onProfileFill(m: any) {
    const files = Array.isArray(m.files) ? m.files : [];
    this.writing++;
    let r;
    try {
      r = profileFill(m.pack, m.site, { root: this.win.document, files, overwrite: m.overwrite === true,
        experience_index: Number(m.experience_index) || 0, education_index: Number(m.education_index) || 0 });
    } finally { this.writing--; }
    this.send("profile_result", { site: r.site, filled: r.filled, skipped: r.skipped });
  }

  private onFill(m: any) {
    this.ctx = {
      profile: m.profile || {}, packet: m.packet || null, files: Array.isArray(m.files) ? m.files : [],
      saved_answers: Array.isArray(m.saved_answers) ? m.saved_answers : [],
      options: { easy_apply: !!(m.options && m.options.easy_apply === true), batch: parseBatch(m.options && m.options.batch) },
    };
    this.gate.enabled = this.ctx.options.easy_apply;
    // Yeni fill: değişmemişlik yeniden başlar. Tek kullanım (used) sayfa ömrü boyunca kalır.
    this.batchGate.batch = this.ctx.options.batch;
    this.batchGate.readyHash = null;
    this.batchGate.dirty = false;
    this.batchGate.final = false;
    this.saved = new AnswerBook();
    for (const a of this.ctx.saved_answers) this.saved.add(a.question, a.value);
    this.packetBook = new AnswerBook();
    for (const a of this.ctx.packet?.answers || []) this.packetBook.add(a.question || a.key, a.answer);
    this.fileCache.clear();
    const s = this.scanNow();
    if (s.present) this.fillPass(s, true);
    else this.sendResult();
  }

  private onAnswers(m: any) {
    for (const it of (m.items || []) as { key: string; value: unknown }[]) {
      if (!it || typeof it.key !== "string") continue;
      const val = it.value == null || it.value === "" ? null : String(it.value);
      this.server.set(it.key, val);
      const sig = this.sigByKey.get(it.key);
      if (sig) this.answerBySig.set(sig, val);
      // Sorulan listeye gelen cevap: tek ek deneme hakkı (kullanıcı dokunmadıysa).
      if (it.value && this.asked.has(it.key) && !this.comboAnswerRetry.has(it.key) && !this.userKeys.has(it.key)) {
        this.comboAnswerRetry.add(it.key);
        this.comboTried.delete(it.key);
      }
    }
    this.waitingAnswers = false;
    const s = this.scanNow();
    if (this.ctx && s.present) this.fillPass(s, true);
    this.flushQuestions();
  }

  private qSig(f: Field): string {
    return [norm(f.label), f.type, (f.options || []).map((o) => norm(o)).join("|")].join("¦");
  }

  /** Soruları tekilleştirerek ister: uçuşta istek varsa sıraya alır, sayfa başına en çok 2 istek. */
  private askQuestions(fields: Field[]) {
    for (const f of fields) {
      this.asked.add(f.key);
      if (this.eeo(f)) continue; // gönüllü kimlik soruları sunucuya/yapay zekaya gitmez
      const sig = this.qSig(f);
      this.sigByKey.set(f.key, sig);
      if (this.askedSigs.has(sig)) continue; // aynı soru zaten soruldu/cevaplandı
      this.queuedQuestions.set(sig, f);
    }
    this.flushQuestions();
  }

  private flushQuestions() {
    if (this.waitingAnswers || !this.queuedQuestions.size) return;
    if (this.answerRequests >= MAX_ANSWER_REQUESTS) { this.log.push("answers_limit"); this.queuedQuestions.clear(); return; }
    const items = [...this.queuedQuestions.entries()].slice(0, MAX_QUESTIONS);
    this.queuedQuestions.clear(); // 30'dan fazlası bu sayfada sorulmaz
    for (const [sig] of items) this.askedSigs.add(sig);
    this.answerRequests++;
    this.waitingAnswers = true;
    this.send("questions", { items: items.map(([, f]) => describe(f)) });
  }

  // ---------- doldurma ----------
  private sensitive(f: Field) {
    return isSensitive({ type: (f as any).password ? "password" : f.type, name: f.name, id: f.id, label: f.label,
      placeholder: f.placeholder, autocomplete: f.autocomplete, aria: f.aria });
  }

  private remember(f: Field) {
    const v = fieldValue(f);
    const s = this.seen.get(f.key);
    if (!s) this.seen.set(f.key, { label: f.label, type: f.type, sensitive: this.sensitive(f), initial: v, last: v });
    else { s.last = v; if (f.label) s.label = f.label; }
  }

  private lang() { return this.ctx?.packet?.lang || "tr"; }

  private profileValue(key: string | null, s: Scan): string | null {
    if (!key || !this.ctx) return null;
    const p = this.ctx.profile || {};
    const g = (k: string) => (p[k] || "").toString().trim();
    switch (key) {
      case "full_name": return g("cv_display_name") || g("full_name") || [g("first_name"), g("middle_name"), g("last_name")].filter(Boolean).join(" ") || null;
      case "preferred_name": return g("preferred_name") || g("first_name") || null;
      case "first_name": {
        const hasMiddle = s.fields.some((f) => (this.adapter?.keyFor?.(f) || matchKey(f)) === "middle_name");
        return (hasMiddle ? g("first_name") : [g("first_name"), g("middle_name")].filter(Boolean).join(" ")) || null;
      }
      case "location": return [g("city"), g("country")].filter(Boolean).join(", ") || null;
      case "phone_country":
      case "country": return g("country") ? localize(g("country"), this.lang()) : null;
      case "cover_letter": return null; // paket kaynağı
      default: return g(key) || null;
    }
  }

  private eeo(f: Field): boolean {
    return isEeo([f.label, f.aria, f.name, f.id].join(" "));
  }

  private resolve(f: Field, s: Scan): { value: string; source: Source } | null {
    if (this.eeo(f)) { // gönüllü kimlik: yalnız kullanıcının kayıtlı cevabı
      const sv = f.label ? this.saved.find(f.label) : null;
      return sv ? { value: sv, source: "saved" } : null;
    }
    const ak = this.adapter?.keyFor?.(f);
    const key = ak ? (ak === "-" ? null : ak) : matchKey(f);
    const pv = this.profileValue(key, s);
    if (pv) return { value: pv, source: "profile" };
    const q = f.label;
    const sv = this.saved.find(q);
    if (sv) return { value: sv, source: "saved" };
    let pk = this.packetBook.find(q);
    if (!pk && key) pk = this.packetBook.find(key);
    if (!pk && key === "cover_letter" && this.ctx?.packet?.cover_letter) {
      const cl = this.ctx.packet.cover_letter;
      if (f.type === "textarea" || cl.length <= 300) pk = cl;
    }
    if (pk) return { value: pk, source: "packet" };
    const srv = this.server.get(f.key) || (f.label ? this.answerBySig.get(this.qSig(f)) : null);
    if (srv) return { value: srv, source: "server" };
    return null;
  }

  private apply(f: Field, value: string): boolean {
    // Kullanıcının odağındaki alan yazma sonrası ona geri verilir (motor odağı çalmaz).
    const prev = this.deepActive();
    const userHeld = prev && prev !== this.doc.body && prev !== this.engineFocused ? prev as HTMLElement : null;
    this.writing++;
    try {
      return this.applyInner(f, value);
    } finally {
      this.writing--;
      // Gölge kök içinde odak geçişleri belgeye focusin olarak ulaşmaz: motorun odağını burada kaydet.
      const now = this.deepActive();
      if (now && now !== prev && now !== this.doc.body) this.engineFocused = now;
      if (userHeld && userHeld.isConnected && !isComboEl(userHeld) && this.deepActive() !== userHeld) {
        this.writing++;
        try { userHeld.focus({ preventScroll: true } as FocusOptions); } catch { /* yok */ } finally { this.writing--; }
        this.engineFocused = null;
      }
    }
  }

  private applyInner(f: Field, value: string): boolean {
    this.writing++;
    try {
      if (f.type === "select") {
        const sel = f.el as HTMLSelectElement;
        const opts = Array.from(sel.options);
        const i = matchOption(opts.map((o) => (o.label || o.text || "").trim()), value);
        if (i < 0) return false;
        writeValue(sel, opts[i].value);
        return sel.selectedIndex === i;
      }
      if (f.type === "radio") {
        const i = matchOption(f.options || [], value);
        if (i < 0 || !f.group) return false;
        toggleChoice(f.group[i], true, f.label);
        return f.group[i].checked;
      }
      if (f.type === "checkbox" || f.type === "file") return false;
      let v = value;
      if (f.type === "date" && (f.el as HTMLInputElement).type === "date" && !/^\d{4}-\d{2}-\d{2}$/.test(v)) return false;
      if (f.type === "number") { const m = /-?\d+(\.\d+)?/.exec(v); if (!m) return false; v = m[0]; }
      if (f.type !== "textarea" && f.type !== "date" && f.type !== "number") v = localize(v, this.lang());
      const max = (f.el as HTMLInputElement).maxLength;
      if (max > 0 && v.length > max) v = v.slice(0, max);
      writeValue(f.el, v);
      // React kontrollü alan: yerel ayarlayıcı + input/change/blur sonrası değer doğrulanır; tutmadıysa bir kez daha.
      if (nativeValue(f.el) !== v) writeValue(f.el, v);
      return fieldValue(f) === v || ((f.el as HTMLInputElement).value || "").length > 0; // maske/biçimleyici değeri değiştirebilir
    } catch (e) {
      if (e instanceof UnsafeAction) return false;
      return false;
    } finally {
      this.writing--;
    }
  }

  private fileFor(spec: FileSpec): File | null {
    const k = spec.kind + ":" + spec.name;
    let f = this.fileCache.get(k);
    if (f) return f;
    f = specToFile(this.win, spec) || undefined;
    if (f) this.fileCache.set(k, f);
    return f || null;
  }

  private fileKind(f: Field): "cv" | "cover_letter" | null {
    const blob = [f.label, f.aria, f.name, f.id].join(" ").toLowerCase();
    const pick = (b: string) => /resume|\bcv\b|cv|ozgecmis|özgeçmiş|curriculum/.test(b) ? "cv" : /cover|on yazi|ön yazı|motivation|motivasyon/.test(b) ? "cover_letter" : null;
    return pick(blob) as any || pick((f.context || "").toLowerCase()) as any || null;
  }

  private accepts(accept: string, file: File): boolean { return acceptsFile(accept, file); }

  private handleFile(f: Field, s: Scan) {
    const input = f.el as HTMLInputElement;
    if (input.files && input.files.length) { this.files.set(f.key, { key: f.key, kind: this.fileKind(f) || "cv", ok: true }); return; }
    let kind = this.fileKind(f);
    const fileInputs = s.fields.filter((x) => x.type === "file");
    if (!kind) {
      const cvTaken = fileInputs.some((x) => x !== f && this.fileKind(x) === "cv");
      kind = cvTaken || fileInputs.indexOf(f) > 0 ? null : "cv";
    }
    const spec = kind ? this.ctx!.files.find((x) => x.kind === kind) : undefined;
    if (!kind || !spec) {
      if (f.required || kind) this.addMissing(f);
      else this.skipped.set(f.key, { key: f.key, label: f.label, reason: "unknown" });
      return;
    }
    const file = this.fileFor(spec);
    let ok = !!file && this.accepts(f.accept || "", file);
    if (ok) { this.writing++; try { ok = writeFiles(input, [file!]); } finally { this.writing--; } }
    this.files.set(f.key, { key: f.key, kind, ok });
    if (ok) { this.filled.set(f.key, { key: f.key, label: f.label, source: "profile" }); this.missing.delete(f.key); unmark(f.markEl); }
    else this.addMissing(f);
  }

  private addMissing(f: Field) {
    this.filled.delete(f.key);
    this.missing.set(f.key, describe(f));
    markMissing(f.markEl);
  }

  /** Bir adımı doldurur. Gönder'e basmaz; yalnız ileri butonu (safe.clickNext). */
  fillPass(s: Scan, forceResult = false) {
    if (!this.ctx) return;
    const before = JSON.stringify([...this.filled.keys(), ...this.missing.keys(), ...this.skipped.keys(), ...this.files.values()]);
    const newQuestions: Field[] = [];
    const comboJobs: { f: Field; r: { value: string; source: Source } | null }[] = [];
    for (const f of s.fields) {
      if (this.sensitive(f)) { this.skipped.set(f.key, { key: f.key, label: f.label, reason: "sensitive" }); continue; }
      if (f.type === "file") { this.handleFile(f, s); continue; }
      if (f.type !== "checkbox" && this.eeo(f) && !fieldValue(f) && !this.resolve(f, s)) {
        // Gönüllü kimlik sorusu, kayıtlı cevap yok: boş kalır, sorulmaz, ilk seçenek seçilmez.
        if (f.required) this.addMissing(f);
        else { this.skipped.set(f.key, { key: f.key, label: f.label, reason: "eeo" }); this.missing.delete(f.key); unmark(f.markEl); }
        continue;
      }
      if (f.type === "checkbox" && f.group && f.group.length > 1) {
        let any = false;
        for (const [i, el] of f.group.entries()) {
          if (el.checked && isMarketing((f.options?.[i] || "") + " " + f.label)) {
            this.writing++; try { toggleChoice(el, false, f.label); } catch { /* yut */ } finally { this.writing--; }
          }
          any = any || el.checked;
        }
        if (any) { this.missing.delete(f.key); unmark(f.markEl); }
        else if (f.required) this.addMissing(f);
        else this.skipped.set(f.key, { key: f.key, label: f.label, reason: isMarketing(f.label) ? "marketing" : "unknown" });
        continue;
      }
      if (f.type === "checkbox") {
        const el = f.el as HTMLInputElement;
        if (isMarketing(f.label + " " + f.name + " " + f.id)) {
          if (el.checked) { this.writing++; try { toggleChoice(el, false, f.label); } catch { /* yut */ } finally { this.writing--; } }
          this.skipped.set(f.key, { key: f.key, label: f.label, reason: "marketing" });
        } else if (!el.checked && f.required) this.addMissing(f);
        else if (!el.checked) this.skipped.set(f.key, { key: f.key, label: f.label, reason: "unknown" });
        else { this.missing.delete(f.key); unmark(f.markEl); }
        continue;
      }
      if (f.combo) {
        if (this.comboBusy) continue;
        const cv = fieldValue(f);
        if (cv) {
          if (!this.filled.has(f.key)) this.filled.set(f.key, { key: f.key, label: f.label, source: this.seen.get(f.key)?.engine !== undefined ? "profile" : "page" });
          this.missing.delete(f.key); unmark(f.markEl);
          continue;
        }
        if (this.userKeys.has(f.key)) { this.addMissing(f); continue; }
        const r = this.resolve(f, s);
        const sig = r ? r.value : "";
        if (this.comboTried.has(f.key)) { this.addMissing(f); continue; } // en çok bir açma denemesi
        if (!r && this.eeo(f)) { this.skipped.set(f.key, { key: f.key, label: f.label, reason: "eeo" }); this.missing.delete(f.key); unmark(f.markEl); continue; }
        void sig;
        comboJobs.push({ f, r });
        continue;
      }
      if (f.buttons) {
        const cur = fieldValue(f);
        if (cur) {
          // Çatı basışı bir sonraki karede işleyebilir: motorun bastığı değerse kaynağı koru.
          const mine = this.pressTried.get(f.key) && matchOption([cur], this.pressTried.get(f.key)!) === 0;
          if (mine && this.seen.get(f.key)!.engine === undefined) this.seen.get(f.key)!.engine = cur;
          if (!this.filled.has(f.key)) this.filled.set(f.key, { key: f.key, label: f.label, source: mine ? this.pressSource.get(f.key)! : "page" });
          this.missing.delete(f.key); unmark(f.markEl);
          continue;
        }
        const r = this.resolve(f, s);
        const i = r ? matchOption(f.options || [], r.value) : -1;
        if (r && i >= 0 && this.pressTried.get(f.key) !== r.value) {
          this.pressTried.set(f.key, r.value);
          this.pressSource.set(f.key, r.source);
          this.writing++;
          try { pressChoice(f.buttons[i], f.buttons); } catch { /* reddedildi */ } finally { this.writing--; }
          if (isPressed(f.buttons[i])) {
            this.seen.get(f.key)!.engine = fieldValue(f);
            this.filled.set(f.key, { key: f.key, label: f.label, source: r.source });
            this.missing.delete(f.key); unmark(f.markEl);
            continue;
          }
        }
        this.addMissing(f);
        if (!r && !this.asked.has(f.key) && f.label) newQuestions.push(f);
        continue;
      }
      const cur = fieldValue(f);
      const seen = this.seen.get(f.key)!;
      if (cur) {
        if (!this.filled.has(f.key)) this.filled.set(f.key, { key: f.key, label: f.label, source: seen.engine !== undefined ? "profile" : "page" });
        this.missing.delete(f.key);
        unmark(f.markEl);
        continue;
      }
      const nWrites = this.writes.get(f.key) || 0;
      const r = this.userKeys.has(f.key) || nWrites >= MAX_WRITES_PER_FIELD ? null : this.resolve(f, s);
      if (r) this.writes.set(f.key, nWrites + 1);
      if (r && this.apply(f, r.value)) {
        seen.engine = fieldValue(f);
        seen.last = seen.engine;
        this.filled.set(f.key, { key: f.key, label: f.label, source: r.source });
        this.missing.delete(f.key);
        unmark(f.markEl);
        continue;
      }
      this.addMissing(f);
      if (!r && !this.asked.has(f.key) && f.label && nWrites < MAX_WRITES_PER_FIELD) newQuestions.push(f);
    }
    const after = JSON.stringify([...this.filled.keys(), ...this.missing.keys(), ...this.skipped.keys(), ...this.files.values()]);
    this.pendingCombos = comboJobs.length > 0;
    if (forceResult || after !== before) this.sendResult();
    if (newQuestions.length) this.askQuestions(newQuestions);
    if (comboJobs.length && this.userHolding()) {
      // Kullanıcı bir alanda: açılır listeler odağı alacağı için sonra denenir.
      for (const { f } of comboJobs) this.addMissing(f);
      comboJobs.length = 0;
      clearTimeout(this.comboRetry);
      this.comboRetry = setTimeout(() => { if (!this.writing) this.refresh(false); }, USER_QUIET_MS);
    }
    if (comboJobs.length) {
      if (!(forceResult || after !== before)) this.sendResult();
      this.idle = this.runCombos(comboJobs).catch((e) => this.send("error", { message: String(e && e.message || e).slice(0, 300) }));
      return;
    }
    this.releaseFocus();
    this.stepLogic(s);
  }

  // ---------- açılır listeler (react-select, ARIA combobox) ----------
  private findListbox(el: HTMLElement): HTMLElement | null {
    if (el.hasAttribute("aria-expanded") && el.getAttribute("aria-expanded") !== "true") return null;
    for (const a of ["aria-controls", "aria-owns"]) {
      const id = el.getAttribute(a);
      const n = id ? byId(el, id) : null;
      if (n) return n as HTMLElement;
    }
    if (el.id) { const n = byId(el, `react-select-${el.id}-listbox`); if (n) return n as HTMLElement; }
    // react-select: yalnız bu bileşenin kapsayıcısında ara (başka bir açık menü karışmasın)
    let p: Element | null = el;
    for (let i = 0; i < 6 && p; i++, p = p.parentElement) {
      if (/(^|\s)[\w-]*(-container|__container)(\s|$)/.test((p as HTMLElement).className || "")) {
        const m = p.querySelector('[role=listbox], [class*="menu-list"], [class*="MenuList"]');
        return (m as HTMLElement) || null;
      }
    }
    const all = deepAll(this.doc, "[role=listbox]").filter((x) => isVisible(x));
    return all.length === 1 ? (all[0] as HTMLElement) : null;
  }

  private optionEls(lb: HTMLElement): HTMLElement[] {
    let o = Array.from(lb.querySelectorAll("[role=option]"));
    if (!o.length) o = Array.from(lb.querySelectorAll('[class*="__option"], [class*="-option"]'));
    return o.filter((x) => x.getAttribute("aria-disabled") !== "true") as HTMLElement[];
  }

  private async waitFor<T>(fn: () => T | null, ms = 800): Promise<T | null> {
    const end = Date.now() + ms;
    for (;;) {
      const v = fn();
      if (v) return v;
      if (Date.now() > end) return null;
      await new Promise((r) => setTimeout(r, 25));
    }
  }

  private async runCombos(jobs: { f: Field; r: { value: string; source: Source } | null }[]) {
    this.comboBusy = true;
    this.pendingCombos = false;
    const ask: Field[] = [];
    let deadOpens = 0;
    try {
      for (const { f, r } of jobs) {
        const el = f.el as unknown as HTMLElement;
        if (this.userKeys.has(f.key) || this.comboTried.has(f.key) || this.userHolding()) { this.addMissing(f); continue; }
        if (deadOpens >= 2) { this.comboTried.set(f.key, r ? r.value : ""); this.addMissing(f); continue; } // açılmayan listeler: boşa bekleme
        this.comboTried.set(f.key, r ? r.value : "");
        this.writing++;
        try { openCombo(el); } catch { this.writing--; this.addMissing(f); continue; }
        this.writing--;
        const probe = () => { const lb = this.findListbox(el); const o = lb ? this.optionEls(lb) : []; return o.length ? o : null; };
        let opts = await this.waitFor(probe, 600);
        for (const attempt of [0, 1, 0]) {
          if (opts || el.getAttribute("aria-expanded") === "true") break;
          // Önceki listenin odağı/kapanışı oturmamış olabilir: odağı bırak, bekle, yeniden dene.
          const a = this.doc.activeElement as HTMLElement | null;
          if (a && a !== this.doc.body) a.blur();
          await new Promise((res) => setTimeout(res, 200));
          this.writing++;
          try { openCombo(el, attempt); } catch { /* yok */ } finally { this.writing--; }
          opts = await this.waitFor(probe, 900);
        }
        let picked = false;
        deadOpens = opts ? 0 : deadOpens + 1;
        if (opts) {
          const texts = opts.map((o) => (o.textContent || "").replace(/\s+/g, " ").trim());
          this.comboOptions.set(f.key, texts);
          f.options = texts;
          const i = r ? matchOptionStrict(texts, r.value) : -1;
          if (i >= 0) {
            this.writing++;
            try { pickOption(opts[i]); picked = true; } catch { /* reddedildi */ } finally { this.writing--; }
          }
        }
        if (!picked) await this.ensureClosed(f, el);
        await new Promise((res) => setTimeout(res, 150)); // menü kapanışı ve odak geri dönüşü otursun (odak sonda releaseFocus ile bırakılır)
        { const now = this.deepActive(); if (now && now !== this.doc.body && Date.now() - this.lastUserTouch >= USER_QUIET_MS) this.engineFocused = now; }
        // Liste girdisinde odak kalmasın: sonraki dokunuş/odak dönüşü menüyü yeniden açmasın.
        if (!this.userKeys.has(f.key) && Date.now() - this.lastUserTouch >= USER_QUIET_MS) {
          const a = this.deepActive() as HTMLElement | null;
          if (a && a !== this.doc.body && isComboEl(a)) { this.writing++; try { a.blur(); } catch { /* yok */ } finally { this.writing--; } this.engineFocused = null; }
        }
        const v = fieldValue(f);
        if (picked && v) {
          this.seen.get(f.key)!.engine = v;
          this.filled.set(f.key, { key: f.key, label: f.label, source: r!.source });
          this.missing.delete(f.key); unmark(f.markEl);
        } else {
          this.addMissing(f);
          if (!this.asked.has(f.key) && f.label && f.options?.length) ask.push(f);
        }
      }
    } finally {
      this.comboBusy = false;
    }
    if (ask.length) this.askQuestions(ask);
    const s = this.scanNow();
    if (s.present) this.fillPass(s, true); else { this.sendResult(); this.stepLogic(s); }
  }

  private comboOpen(el: HTMLElement): boolean {
    if (el.getAttribute("aria-expanded") === "true") return true;
    const lb = this.findListbox(el);
    return !!lb && isVisible(lb);
  }

  /** Motorun açıp seçemediği menüyü kapatır; kullanıcı o listeye son 5 sn'de dokunduysa dokunmaz. */
  private async ensureClosed(f: Field, el: HTMLElement) {
    if (this.userKeys.has(f.key)) return;
    this.writing++;
    try { closeCombo(el); } finally { this.writing--; }
    if (!(await this.waitFor(() => this.comboOpen(el) ? null : true, 300))) {
      if (this.userKeys.has(f.key)) return;
      this.writing++;
      try { closeCombo(el, true); el.blur(); const a = this.deepActive() as HTMLElement | null; if (a && a !== this.doc.body && isComboEl(a)) a.blur(); }
      catch { /* yok */ } finally { this.writing--; }
      if (!(await this.waitFor(() => this.comboOpen(el) ? null : true, 300))) this.log.push(`combo_open_left:${f.key}`);
    }
  }

  /** İç günlük (fill_result'a girmez). */
  readonly log: string[] = [];

  /** Doldurma bitince odak motorun taşıdığı alanda kalmasın (telefonda klavye açılmasın).
   *  Yalnız motorun odakladığı öğe bırakılır; kullanıcı son 5 sn'de dokunduysa hiçbir şey yapılmaz. */
  releaseFocus() {
    if (this.comboBusy) return; // açılır liste işi sürerken odağı bırakmak menüyü kapatır
    if (Date.now() - this.lastUserInput < USER_QUIET_MS || Date.now() - this.lastUserTouch < USER_QUIET_MS) return;
    const a = this.deepActive();
    if (!a || a === this.doc.body || !this.engineFocused || a !== this.engineFocused) return;
    this.engineFocused = null;
    try { (a as HTMLElement).blur(); } catch { /* yok */ }
  }

  /** Kullanıcı son 5 sn'de dokundu ve odak motorun olmayan bir öğede. */
  private userHolding(): boolean {
    if (Date.now() - this.lastUserTouch >= USER_QUIET_MS) return false;
    const a = this.deepActive();
    return !!a && a !== this.doc.body && a !== this.engineFocused;
  }

  private deepActive(): Element | null {
    let a: Element | null = this.doc.activeElement;
    while (a && (a as any).shadowRoot && (a as any).shadowRoot.activeElement) a = (a as any).shadowRoot.activeElement;
    return a;
  }

  private keyOf(el: Element | null): string | null {
    if (!el || !el.getAttribute) return null;
    return el.getAttribute("data-tph-key") || el.closest?.("[data-tph-key]")?.getAttribute("data-tph-key") || null;
  }

  private onUserTouch(e: Event) {
    if (!this.opts.trusted(e)) return;
    this.lastUserTouch = Date.now();
    const t = ((e as any).composedPath?.()[0] || e.target) as Element | null;
    const k = this.keyOf(t);
    if (k) this.userKeys.add(k);
    if (Date.now() - this.lastUserActiveSent > 2000) {
      this.lastUserActiveSent = Date.now();
      this.send("user_active", {});
    }
  }

  private onFocusIn(e: Event) {
    const t = ((e as any).composedPath?.()[0] || e.target) as Element | null;
    if (this.writing || this.comboBusy) {
      this.engineFocused = this.deepActive() || t; // gölge DOM: olay hedefi kök olabilir
      return;
    }
    // Motor dışı odak (kullanıcı ya da sayfa): motorun değil, bırakılmaz.
    this.engineFocused = null;
    if (this.opts.trusted(e) && Date.now() - this.lastUserTouch < USER_QUIET_MS) { const k = this.keyOf(t); if (k) this.userKeys.add(k); }
  }

  private sendResult() {
    this.send("fill_result", {
      filled: [...this.filled.values()],
      missing: [...this.missing.values()],
      skipped: [...this.skipped.values()],
      files: [...this.files.values()],
      complete: this.completeness(this.lastScan),
    });
  }

  /** Form tamamlık raporu (complete.ts). */
  completeness(s: Scan | null): Complete {
    return computeComplete({
      doc: this.doc, url: this.win.location.href, scan: s, busy: this.comboBusy || this.pendingCombos,
      sensitive: (f) => this.sensitive(f),
      keyFor: (f) => { const ak = this.adapter?.keyFor?.(f); return ak ? (ak === "-" ? null : ak) : matchKey(f); },
      fileKind: (f) => (this.files.get(f.key)?.kind as "cv" | "cover_letter" | undefined) || this.fileKind(f),
      fileFailed: (f) => this.files.get(f.key)?.ok === false,
    });
  }

  private stepKey(f: Field) { return `${f.name || f.id || ""}|${f.label}`; }

  private stepSnapshot(s: Scan): Record<string, string> {
    const out: Record<string, string> = {};
    for (const f of s.fields) {
      if (this.sensitive(f)) continue;
      out[this.stepKey(f)] = fieldValue(f);
    }
    return out;
  }

  private stepLogic(s: Scan) {
    const sig = s.fields.map((f) => this.stepKey(f)).join("¦");
    if (sig !== this.lastSig) { this.lastSig = sig; if (!this.stepSigs.includes(sig)) this.stepSigs.push(sig); }
    this.stepValues.set(sig, this.stepSnapshot(s));
    const hasSubmit = s.buttons.some((b) => b.kind === "submit" && !isOpenButton(b.text));
    const nexts = s.buttons.filter((b) => b.kind === "next");
    const multi = s.step.stepped || nexts.length > 0 || this.stepSigs.length > 1;
    const final = hasSubmit;
    if (multi) {
      const index = s.step.current ?? this.stepSigs.indexOf(sig) + 1;
      const body: Record<string, unknown> = { index, final };
      if (s.step.total) body.total = s.step.total;
      const k = canonicalJson(body);
      if (k !== this.lastStepMsg) { this.lastStepMsg = k; this.send("step", body); }
    }
    const requiredMissing = s.fields.some((f) => this.missing.has(f.key) && (f.required || f.type === "file" && this.files.get(f.key)?.ok === false));
    const isLI = !!this.adapter?.easyApply;
    this.batchGate.linkedin = isLI;
    this.batchGate.final = final && !nexts.length;
    if (this.batchGate.final && !isLI && this.ctx?.options.batch) this.readyBatch(s);
    else if (!this.batchGate.used) this.batchGate.readyHash = null;
    if (final) {
      if (isLI && this.ctx?.options.easy_apply && !requiredMissing && !this.waitingAnswers) this.readyEasyApply(s);
      return;
    }
    if (!nexts.length || requiredMissing || this.waitingAnswers) return;
    const allowed = this.adapter?.autoAdvance ? this.adapter.autoAdvance(this.ctx!.options) : true;
    if (!allowed || this.advances >= MAX_STEPS || this.lastAdvanced === sig) return;
    this.lastAdvanced = sig;
    try {
      clickNext(nexts[0].el, s.step);
      this.advances++;
    } catch (e) {
      if (!(e instanceof UnsafeAction)) throw e;
    }
  }

  // ---------- Easy Apply ----------
  snapshotHash(live: boolean): string {
    if (live) {
      const s = this.scanNow();
      this.stepValues.set(this.lastSig, this.stepSnapshot(s));
    }
    const steps = this.stepSigs.map((sig) => this.stepValues.get(sig) || {});
    return sha256(canonicalJson({ url: this.win.location.href, steps }));
  }

  private readyEasyApply(s: Scan) {
    const hash = this.snapshotHash(false);
    if (this.gate.readyHash === hash && !this.gate.dirty) return;
    if (this.gate.used) return;
    this.gate.readyHash = hash;
    this.gate.dirty = false;
    const cv = [...this.files.values()].find((f) => f.kind === "cv" && f.ok);
    const cvName = this.ctx?.files.find((f) => f.kind === "cv")?.name;
    const summary: Record<string, unknown> = { steps: this.stepSigs.length, fields_filled: this.filled.size };
    const title = textOf(this.doc.querySelector(".job-details-jobs-unified-top-card__job-title, .jobs-unified-top-card__job-title, h1, [data-tph-title]")) || "";
    const company = textOf(this.doc.querySelector(".job-details-jobs-unified-top-card__company-name, .jobs-unified-top-card__company-name, [data-tph-company]")) || "";
    if (title) summary.title = title.slice(0, 120);
    if (company) summary.company = company.slice(0, 120);
    if (cv && cvName) summary.cv_file = cvName;
    void s;
    this.send("easy_apply_ready", { snapshot_hash: hash, summary });
  }

  private onEasyApplySubmit(m: any) {
    const reason = this.adapter?.easyApply
      ? easyApplySubmit(m as EasyApplyApproval, this.gate)
      : "not_easy_apply";
    if (reason === null) this.submitted = true;
    this.send("easy_apply_result", reason === null ? { ok: true } : { ok: false, reason });
  }

  // ---------- toplu başvuru ----------
  /** Toplu gönderim karması: URL + bu adımın alanları ve değerleri (hassas alanlar hariç). */
  batchHash(): string {
    const s = this.scanNow();
    return sha256(canonicalJson({ url: this.win.location.href, sig: s.fields.map((f) => this.stepKey(f)), values: this.stepSnapshot(s) }));
  }

  /** Son adımda ve form tamamsa karmayı alır; host batch_submit ile bu duruma göre gönderim ister. */
  private readyBatch(s: Scan) {
    if (this.batchGate.used || this.batchGate.dirty) return;
    this.batchGate.readyHash = this.completeness(s).ok ? this.batchHash() : null;
  }

  private onBatchSubmit(m: any) {
    let reason: string | null;
    if (this.submitted && !this.batchGate.used) reason = "already_submitted";
    else {
      let host = "";
      try { host = new URL(this.win.location.href).hostname; } catch { /* yok */ }
      this.batchGate.linkedin = !!this.scanNow() && (!!this.adapter?.easyApply || /(^|\.)linkedin\.com$/i.test(host));
      this.holdObserved = true;
      try {
        reason = batchSubmit({ batch_id: m.batch_id, job_id: m.job_id, token: m.token }, this.batchGate);
      } finally {
        this.holdObserved = false;
      }
    }
    if (reason === null) this.lastSubmitClick = Date.now();
    this.send("batch_submit_result", reason === null ? { ok: true, reason: null } : { ok: false, reason });
    // Gönderim gözlemi (form_submit) sonuçtan sonra; başarı metni/URL değişimi mevcut gözlemle gelir.
    const held = this.heldEvidence;
    this.heldEvidence = null;
    if (held && reason === null) this.observed(held);
  }

  // ---------- gönderim gözlemi ----------
  private onInput(e: Event) {
    if (this.writing) return;
    // Son fill'den sonra motor dışı her input/change toplu gönderimi geçersiz kılar (bir sonraki fill'e kadar).
    if (this.ctx?.options.batch && !this.batchGate.used) { this.batchGate.dirty = true; this.batchGate.readyHash = null; }
    if (e.isTrusted) this.lastUserInput = Date.now();
    if (this.gate.readyHash && !this.gate.dirty && !this.gate.used) {
      this.gate.dirty = true;
      this.send("easy_apply_invalidated", { reason: "changed" });
    }
    const el = e.target as HTMLElement;
    if (!el || !el.getAttribute) return;
    const key = el.getAttribute("data-tph-key");
    if (key) {
      unmark(el);
      const box = el.closest("[data-tph-missing]");
      if (box && (el as HTMLInputElement).type === "radio") unmark(box);
      const s = this.seen.get(key);
      if (s && (el as HTMLInputElement).type !== "radio") s.last = (el as HTMLInputElement).value ?? s.last;
      if (s && (el as HTMLInputElement).type === "radio" && this.lastScan) {
        const f = this.lastScan.fields.find((x) => x.group?.includes(el as HTMLInputElement));
        if (f) this.seen.get(f.key)!.last = fieldValue(f);
      }
    }
  }

  private editedAnswers() {
    if (this.lastScan) for (const f of this.lastScan.fields) if (f.el.isConnected) this.remember(f);
    const out: { question: string; value: string }[] = [];
    for (const [, s] of this.seen) {
      if (s.sensitive || !TEXTY.has(s.type) || !s.label) continue;
      const v = (s.last || "").trim();
      if (!v) continue;
      if (s.engine !== undefined ? v === s.engine.trim() : v === (s.initial || "").trim()) continue;
      out.push({ question: s.label.slice(0, 300), value: v.slice(0, 4000) });
    }
    return out;
  }

  private observed(evidence: string) {
    if (this.submitted) return;
    if (this.holdObserved) { if (!this.heldEvidence) this.heldEvidence = evidence; return; }
    this.submitted = true;
    this.send("submit_observed", { url: this.win.location.href, ats: this.adapter?.id ?? null, evidence, edited: this.editedAnswers() });
  }

  private onSubmit(e: Event) {
    if (!this.formSeen) return;
    const form = e.target as HTMLFormElement;
    if (form && form.querySelectorAll && form.querySelectorAll("input:not([type=hidden]),textarea,select").length < 2) return;
    this.observed("form_submit");
  }

  private onClick(e: Event) {
    if (!e.isTrusted || !this.formSeen) return;
    const t = (e.target as Element | null)?.closest?.("button, input[type=submit], [role=button], a") as HTMLElement | null;
    if (!t) return;
    const s = this.lastScan;
    if (!s || !s.present) return;
    const b = s.buttons.find((x) => x.el === t);
    if (!b || b.kind !== "submit" || isOpenButton(b.text)) return;
    const form = (t as HTMLButtonElement).form || t.closest("form");
    if (form && typeof form.checkValidity === "function" && !form.checkValidity()) return;
    this.lastSubmitClick = Date.now();
    this.observed("submit_click");
  }

  private checkUrl() {
    const href = this.win.location.href;
    if (href === this.lastUrl) return;
    const prev = this.lastUrl;
    this.lastUrl = href;
    if (!prev || !this.formSeen) return;
    if (Date.now() - this.lastSubmitClick < 30000 || SUCCESS_URL.test(href)) this.observed("url_change");
  }

  private checkSuccess() {
    if (this.submitted || !this.formSeen || this.successAtLoad) return;
    if (isSuccessText(textOf(this.doc.body))) this.observed("success_text");
  }
}

export { ADAPTERS };

/** fill.options.batch: {id, approved_at, auto_submit, expires_at, token}; eksik ya da bozuksa null (toplu gönderim yok). */
function parseBatch(b: any): BatchOptions | null {
  if (!b || typeof b !== "object") return null;
  const id = typeof b.id === "string" || typeof b.id === "number" ? String(b.id) : "";
  if (!id) return null;
  const exp = b.expires_at;
  if (typeof exp !== "string" && typeof exp !== "number") return null;
  const token = typeof b.token === "string" ? b.token : "";
  return { id, auto_submit: b.auto_submit === true, expires_at: exp, token, ...(typeof b.approved_at === "string" ? { approved_at: b.approved_at } : {}) };
}

/** Örnek düzeyindeki (React izleyici) getter'ı atlayıp DOM'daki gerçek değeri okur. */
function nativeValue(el: Element): string {
  let p: any = Object.getPrototypeOf(el);
  while (p) {
    const d = Object.getOwnPropertyDescriptor(p, "value");
    if (d && d.get) return String(d.get.call(el) ?? "");
    p = Object.getPrototypeOf(p);
  }
  return String((el as any).value ?? "");
}

/** Açılır liste girdisi: role=combobox, react-select girdisi ya da kapsayıcısı. Motor buraya odak geri vermez. */
function isComboEl(el: Element): boolean {
  if (el.getAttribute("role") === "combobox" || el.getAttribute("aria-autocomplete")) return true;
  if (/react-select|select__input/.test(el.id + " " + ((el as HTMLElement).className || ""))) return true;
  return !!el.closest?.('[class*="select__control"], [class*="-control"][class*="select"], [class*="select__container"], [class*="-container"] [class*="__input"]');
}
