/**
 * Sekme başına doldurma oturumu (arka plan betiğinde yaşar). Android'deki BrowserScreen akışının eşi:
 * motor mesajı -> route() -> eylemler (fill gönder, sunucudan cevap iste, gönderimi kaydet, Easy Apply kartı).
 * Tarayıcı API'leri `HostDeps` ile verilir; birim testlerde sahteleri kullanılır.
 */
import { eaReduce, type EaEvent, type EaState } from "./easyApply";
import { markFillSent, pendingFills, route, totals, type Frames, type RouteAction, type Totals } from "./route";
import { parseEngineMsg, type FileBlob, type FillContext, type HostCmd, type Payload } from "./protocol";
import { cvFileName, savedList, type Res } from "./api";

export type Done = { duplicate: boolean; via: "in_app" | "easy_apply"; error?: string };

export type TabView = {
  tabId: number;
  url: string;
  armed: boolean;
  preparing: boolean;
  jobId: string | null;
  lookup: "idle" | "pending" | "none" | "found" | "unsupported";
  job: { title: string | null; company: string | null; url: string | null } | null;
  notes: string[];
  totals: Totals;
  filled: { label: string; source: string }[];
  skipped: number;
  copyAnswers: { question: string; answer: string }[];
  coverLetter: string | null;
  ea: EaState;
  done: Done | null;
  engineErr: string | null;
  savedEdited: number;
};

export interface HostApi {
  fillContext(jobId: string): Promise<Res<FillContext>>;
  profile(): Promise<Res<Record<string, string>>>;
  downloadCv(url: string): Promise<string | null>;
  lookup(url: string): Promise<Res<{ job_id: string | null }>>;
  answers(body: { job_id?: string; url: string; lang?: string; questions: any[] }): Promise<Res<{ answers: { key: string; value: string | null }[] }>>;
  savedAnswers?(): Promise<Res<any>>;
  saveAnswers(items: { question: string; value: string }[]): Promise<Res<unknown>>;
  observed(body: Record<string, unknown>): Promise<Res<{ duplicate: boolean }>>;
  approve(body: Record<string, unknown>): Promise<Res<{ approval_id: string | number; expires_at: string }>>;
  approvalResult(id: string, body: { snapshot_hash: string; ok: boolean; reason?: string }): Promise<Res<unknown>>;
}

export interface HostDeps {
  api: HostApi;
  post(tabId: number, frameId: number, cmd: HostCmd): void;
  inject(tabId: number, frameIds?: number[]): Promise<void>;
  notify(tabId: number, kind: "easy_apply" | "done", title: string, message: string): void;
  changed(tabId: number): void;
}

export class TabHost {
  tabId: number;
  url = "";
  armed = false;
  preparing = false;
  jobId: string | null = null;
  lookup: TabView["lookup"] = "idle";
  ctx: FillContext | null = null;
  payload: Payload | null = null;
  frames: Frames = {};
  ea: EaState = { k: "idle" };
  done: Done | null = null;
  engineErr: string | null = null;
  notes: string[] = [];
  observed = false;
  savedEdited = 0;
  private lookedUp = "";
  private prepSeq = 0;

  constructor(tabId: number, private d: HostDeps) { this.tabId = tabId; }

  view(): TabView {
    const t = totals(this.frames);
    const filled = Object.values(this.frames).flatMap((f) => f.filled.map((x) => ({ label: x.label, source: x.source })));
    const p = this.ctx?.packet;
    return {
      tabId: this.tabId, url: this.url, armed: this.armed, preparing: this.preparing, jobId: this.jobId, lookup: this.lookup,
      job: this.ctx ? { title: this.ctx.job.title, company: this.ctx.job.company, url: this.ctx.job.apply_url || this.ctx.job.url } : null,
      notes: this.notes, totals: t, filled, skipped: 0,
      copyAnswers: (p?.answers ?? []).filter((a) => a.answer).map((a) => ({ question: a.question, answer: a.answer as string })),
      coverLetter: p?.cover_letter || null, ea: this.ea, done: this.done, engineErr: this.engineErr, savedEdited: this.savedEdited,
    };
  }

  private ch() { this.d.changed(this.tabId); }
  private ead(e: EaEvent) { this.ea = eaReduce(this.ea, e); }

  /** Kullanıcı "Doldur"a bastı ya da "Aç ve doldur" ile açtı: yük hazırla, motoru çerçevelere koy. */
  async arm(jobId: string | null, url?: string) {
    if (jobId) this.jobId = jobId;
    if (url && !this.url) this.url = url;
    this.armed = true;
    if (!this.jobId && /^https?:/i.test(this.url)) {
      const r = await this.d.api.lookup(this.url);
      if (r.ok && r.data?.job_id) { this.jobId = String(r.data.job_id); this.lookup = "found"; }
    }
    this.done = null;
    this.observed = false;
    this.engineErr = null;
    this.ch();
    await Promise.all([this.prepare(), this.d.inject(this.tabId).catch(() => { this.notes = [...this.notes, "Bu sayfaya erişim yok. Sayfayı yenileyip tekrar dene."]; })]);
    this.flushPending();
    this.ch();
  }

  async prepare() {
    const seq = ++this.prepSeq;
    this.preparing = true;
    this.ch();
    const jobId = this.jobId;
    const [cr, pr] = await Promise.all([jobId ? this.d.api.fillContext(jobId) : Promise.resolve(null), this.d.api.profile()]);
    if (seq !== this.prepSeq) return;
    const notes: string[] = [];
    let context: FillContext | null = null;
    if (cr && cr.ok) context = cr.data;
    else if (cr && !cr.ok) notes.push(cr.status === 404 ? "Bu ilan için başvuru paketi yok. Paket cevapları olmadan dolduruluyor." : "Başvuru paketi alınamadı. Paket cevapları olmadan dolduruluyor.");
    else notes.push("Sekme bir ilanla eşleşmedi. Yalnız profil ve kayıtlı cevaplar kullanılıyor.");
    const profile = pr.ok ? pr.data : {};
    if (!pr.ok) notes.push(pr.status === 401 ? "Oturum kapalı. Yan panelden giriş yap." : "Başvuran bilgileri alınamadı.");
    const files: FileBlob[] = [];
    const cv = context?.packet?.cv_url;
    if (cv) {
      const b64 = await this.d.api.downloadCv(cv);
      if (seq !== this.prepSeq) return;
      if (b64) files.push({ kind: "cv", name: cvFileName(profile), mime: "application/pdf", base64: b64 });
      else notes.push("CV indirilemedi. Dosya alanını kendin seç.");
    }
    let saved = context?.saved_answers ?? [];
    if (!context && this.d.api.savedAnswers) {
      const sr = await this.d.api.savedAnswers();
      if (seq !== this.prepSeq) return;
      if (sr.ok) saved = savedList(sr.data);
    }
    this.ctx = context;
    this.payload = {
      profile, packet: context?.packet ?? null, files,
      saved_answers: saved.map((s) => ({ question: s.question, value: s.value })),
      options: { easy_apply: !!context?.easy_apply?.enabled },
    };
    this.notes = notes;
    this.preparing = false;
    this.flushPending();
    this.ch();
  }

  private canFill() { return this.armed && this.payload !== null; }

  private flushPending() {
    if (!this.canFill()) return;
    const ids = pendingFills(this.frames);
    if (!ids.length) return;
    this.frames = markFillSent(this.frames, ids);
    ids.forEach((id) => this.sendFill(id));
  }

  private sendFill(frameId: string) {
    if (this.payload) this.d.post(this.tabId, Number(frameId), { v: 1, type: "fill", ...this.payload });
  }

  /** Ana çerçevede yeni belge: eski çerçeveler ve Easy Apply kartı geçersiz. */
  topNavigated(url: string) {
    this.frames = {};
    this.ead({ t: "page_changed" });
    if (url !== this.url) { this.url = url; this.maybeLookup(url); }
    this.ch();
  }

  frameGone(frameId: number) {
    const k = String(frameId);
    if (this.frames[k]) { const { [k]: _, ...rest } = this.frames; this.frames = rest; this.ch(); }
  }

  maybeLookup(url: string) {
    if (!/^https?:/i.test(url) || this.jobId || url === this.lookedUp) return;
    this.lookedUp = url;
    this.lookup = "pending";
    void this.d.api.lookup(url).then((r) => {
      if (url !== this.lookedUp) return;
      if (r.ok && r.data && r.data.job_id) { this.jobId = String(r.data.job_id); this.lookup = "found"; void this.loadCtx(); }
      else this.lookup = !r.ok && (r.status === 404 || r.status === 405) ? "unsupported" : "none";
      this.ch();
    });
  }

  private async loadCtx() {
    if (!this.jobId || this.ctx) return;
    const r = await this.d.api.fillContext(this.jobId);
    if (r.ok && !this.ctx) { this.ctx = r.data; this.ch(); }
  }

  /** Motor mesajı (çerçeve kimliği sender.frameId). */
  onEngine(frameId: number, frameUrl: string, raw: unknown) {
    const msg = parseEngineMsg(raw);
    if (!msg) return;
    if (msg.type === "hello" && frameId === 0 && msg.frame.url && msg.frame.url !== this.url) { this.url = msg.frame.url; this.maybeLookup(msg.frame.url); }
    const meta = { frameId: String(frameId), isMainFrame: frameId === 0, sourceOrigin: safeOrigin(frameUrl) };
    const { frames, actions } = route(this.frames, meta, msg as any, this.canFill());
    this.frames = frames;
    for (const a of actions) void this.handle(a);
    this.ch();
  }

  private async handle(a: RouteAction) {
    const job = this.ctx?.job;
    const jobPart = this.jobId ? { job_id: this.jobId } : {};
    switch (a.kind) {
      case "send_fill":
        this.sendFill(a.frameId);
        return;
      case "ask_answers": {
        const lang = this.ctx?.packet?.lang;
        const r = await this.d.api.answers({
          ...jobPart, url: this.frames[a.frameId]?.url || this.url, ...(lang === "tr" || lang === "en" ? { lang } : {}),
          questions: a.items.map(({ key, label, type, required, options }) => ({ key, label, type, required, ...(options ? { options } : {}) })),
        });
        const items = a.items.map((q) => ({ key: q.key, value: r.ok ? r.data.answers.find((x) => x.key === q.key)?.value ?? null : null }));
        this.d.post(this.tabId, Number(a.frameId), { v: 1, type: "answers", items });
        return;
      }
      case "submit_observed": {
        if (this.observed) return;
        this.observed = true;
        const m = a.msg as any;
        const r = await this.d.api.observed({
          ...jobPart, url: m.url,
          ...(job?.company ? { company: job.company } : {}), ...(job?.title ? { title: job.title } : {}),
          ...(m.ats ? { ats: m.ats } : {}), evidence: m.evidence, via: "in_app",
        });
        if (m.edited?.length) {
          const s = await this.d.api.saveAnswers(m.edited);
          if (s.ok) this.savedEdited += m.edited.length;
        }
        this.done = r.ok
          ? { duplicate: !!r.data?.duplicate, via: "in_app" }
          : { duplicate: false, via: "in_app", error: r.status === 404 ? "Sunucu başvuruyu kaydetmeyi desteklemiyor. İlanda Başvurdum ile işaretle." : "Başvuru sunucuya kaydedilemedi. İlanda Başvurdum ile işaretle." };
        this.d.notify(this.tabId, "done", "Başvuru kaydedildi", job?.title ? `${job.company ?? ""} ${job.title}`.trim() : "Gönderim görüldü.");
        this.ch();
        return;
      }
      case "easy_apply_ready": {
        const m = a.msg as any;
        this.ead({ t: "ready", frameId: a.frameId, hash: m.snapshot_hash, summary: m.summary, url: this.frames[a.frameId]?.url || this.url });
        if (this.ea.k === "ready") {
          const who = [m.summary.company || job?.company, m.summary.title || job?.title].filter(Boolean).join(", ");
          this.d.notify(this.tabId, "easy_apply", "Easy Apply onayı bekliyor", who ? `${who}. Yan panelden onayla.` : "Yan panelden onayla.");
        }
        this.ch();
        return;
      }
      case "easy_apply_invalidated":
        this.ead({ t: "page_changed" });
        this.ch();
        return;
      case "easy_apply_result": {
        const s = this.ea;
        this.ead({ t: "result", ok: a.ok, reason: a.reason });
        if (s.k === "submitting") {
          await this.d.api.approvalResult(s.approvalId, { snapshot_hash: s.hash, ok: a.ok, ...(a.reason ? { reason: a.reason } : {}) });
          if (a.ok) { this.observed = true; this.done = { duplicate: false, via: "easy_apply" }; }
        }
        this.ch();
        return;
      }
      case "error":
        this.engineErr = a.message || "Doldurma motoru bir hata bildirdi.";
        this.ch();
        return;
    }
  }

  async approve() {
    const s = this.ea;
    if (s.k !== "ready") return;
    this.ead({ t: "approve" });
    this.ch();
    const job = this.ctx?.job;
    const company = s.summary.company || job?.company;
    const title = s.summary.title || job?.title;
    const r = await this.d.api.approve({
      ...(this.jobId ? { job_id: this.jobId } : {}), url: s.url || this.url,
      ...(company ? { company } : {}), ...(title ? { title } : {}), snapshot_hash: s.hash,
    });
    if (!r.ok) { this.ead({ t: "approve_failed", status: r.status, detail: r.detail, retryAfter: r.retryAfter }); this.ch(); return; }
    const approvalId = String(r.data.approval_id);
    if (this.ea.k !== "approving") {
      // Kart bu arada geçersiz oldu: onayı kullanmadan kapat.
      void this.d.api.approvalResult(approvalId, { snapshot_hash: s.hash, ok: false, reason: "changed" });
      this.ch();
      return;
    }
    this.ead({ t: "approved", approvalId, expiresAt: r.data.expires_at });
    this.d.post(this.tabId, Number(s.frameId), { v: 1, type: "easy_apply_submit", approval_id: approvalId, snapshot_hash: s.hash, expires_at: r.data.expires_at });
    this.ch();
  }

  cancelEa() { this.ead({ t: "cancel" }); this.ch(); }
}

function safeOrigin(u: string) { try { return new URL(u).origin; } catch { return ""; } }
