import { describe, expect, it, vi } from "vitest";
import { Router, PANEL_PORT, type RPort } from "../src/lib/router";
import { PORT_NAME } from "../../engine/src/transports/port";
import type { HostApi } from "../src/lib/host";

class P implements RPort {
  posted: any[] = [];
  private m: ((x: any) => void)[] = [];
  private d: (() => void)[] = [];
  constructor(public name: string, public sender?: RPort["sender"]) {}
  postMessage(x: unknown) { this.posted.push(x); }
  onMessage = { addListener: (cb: (x: any) => void) => { this.m.push(cb); } };
  onDisconnect = { addListener: (cb: () => void) => { this.d.push(cb); } };
  emit(x: any) { for (const c of this.m) c(x); }
  disconnect() { for (const c of this.d) c(); }
  of(type: string) { return this.posted.filter((x) => x.type === type); }
}

const ok = <T,>(data: T) => Promise.resolve({ ok: true as const, data });
const fail = (status: number, extra: Record<string, unknown> = {}) => Promise.resolve({ ok: false as const, status, detail: null, retryAfter: null, ...extra });

function mkApi(over: Partial<HostApi> = {}): HostApi & Record<string, any> {
  return {
    fillContext: vi.fn(() => ok({ job: { id: "j1", title: "Backend", company: "Örnek", url: "https://x/1", apply_url: "https://boards.greenhouse.io/x/jobs/1", source: "manual" }, packet: { id: "p1", status: "ready", lang: "tr", cover_letter: "Merhaba", answers: [{ question: "Maaş", answer: "Konuşalım" }], cv_url: "/api/packets/p1/cv.pdf" }, saved_answers: [{ id: 1, question: "Şekil", value: "Hibrit" }] })),
    profile: vi.fn(() => ok({ first_name: "Deniz", last_name: "Örnek", email: "d@example.com" })),
    downloadCv: vi.fn(() => Promise.resolve("JVBERi0=")),
    lookup: vi.fn(() => ok({ job_id: null })),
    answers: vi.fn((b: any) => ok({ answers: b.questions.map((q: any) => ({ key: q.key, value: q.key === "q1" ? "Evet" : null })) })),
    savedAnswers: vi.fn(() => ok([{ id: 2, question: "Genel", value: "Evet" }])),
    saveAnswers: vi.fn(() => ok({})),
    observed: vi.fn(() => ok({ duplicate: false })),
    ...over,
  } as any;
}

function setup(api = mkApi()) {
  const env = { api, inject: vi.fn(() => Promise.resolve()), openTab: vi.fn(() => Promise.resolve(7)), notify: vi.fn() };
  const r = new Router(env);
  const panel = new P(PANEL_PORT);
  r.onConnect(panel);
  const frame = (tabId: number, frameId: number, url: string) => { const p = new P(PORT_NAME, { tab: { id: tabId }, frameId, url }); r.onConnect(p); return p; };
  return { r, env, api, panel, frame };
}
const flush = () => new Promise((res) => setTimeout(res, 0));
const hello = (url: string, form = true) => ({ v: 1, type: "hello", frame: { url, top: false }, ats: "greenhouse", form: form ? { fields: [], file_inputs: [] } : null });
const lastView = (p: P) => p.of("state").at(-1)?.view;

describe("router", () => {
  it("keeps ports per frame and fills each frame only after Doldur", async () => {
    const { r, panel, frame, env } = setup();
    const top = frame(5, 0, "https://company.example/careers");
    const ifr = frame(5, 3, "https://boards.greenhouse.io/x/jobs/1");
    top.emit({ ...hello("https://company.example/careers", false), frame: { url: "https://company.example/careers", top: true } });
    ifr.emit(hello("https://boards.greenhouse.io/x/jobs/1"));
    await flush();
    expect(ifr.of("fill")).toHaveLength(0); // bilinen alan adı: kullanıcı basmadan doldurmaz
    await r.panelMsg(panel, { type: "watch", tabId: 5 });
    expect(lastView(panel).totals.frames).toBe(1);
    await r.panelMsg(panel, { type: "arm", tabId: 5, url: "https://company.example/careers" });
    await flush();
    expect(env.inject).toHaveBeenCalledWith(5, undefined);
    expect(ifr.of("fill")).toHaveLength(1);
    expect(top.of("fill")).toHaveLength(0);
    const f = ifr.of("fill")[0];
    expect(f.files).toEqual([]); // ilan yok: paket CV'si yok
    expect(f.saved_answers).toEqual([{ question: "Genel", value: "Evet" }]); // ilan yok: kayıtlı cevaplar ayrı uçtan
    expect(f.profile.first_name).toBe("Deniz");
    expect(f.options).toEqual({});
    // aynı çerçeveden ikinci hello yeniden fill üretmez
    ifr.emit(hello("https://boards.greenhouse.io/x/jobs/1"));
    expect(ifr.of("fill")).toHaveLength(1);
    // sonradan gelen çerçeve kendiliğinden doldurulur
    const late = frame(5, 9, "https://other.example/f");
    late.emit(hello("https://other.example/f"));
    expect(late.of("fill")).toHaveLength(1);
  });

  it("routes questions to answers and fill_result to totals", async () => {
    const { r, panel, frame, api } = setup();
    const ifr = frame(2, 4, "https://a.example/");
    await r.panelMsg(panel, { type: "open", url: "https://a.example/", jobId: "j1" });
    // openTab -> 7; bu testte sekme 2'yi kullan
    await r.panelMsg(panel, { type: "arm", tabId: 2, jobId: "j1" });
    ifr.emit(hello("https://a.example/"));
    ifr.emit({ v: 1, type: "fill_result", filled: [{ key: "f1", label: "Ad", source: "profile" }], missing: [{ key: "q1", label: "Vize?", type: "radio", required: true, options: ["Evet", "Hayır"] }], skipped: [], files: [{ key: "cv", kind: "cv", ok: true }] });
    ifr.emit({ v: 1, type: "questions", items: [{ key: "q1", label: "Vize?", type: "radio", required: true, options: ["Evet", "Hayır"] }, { key: "q2", label: "X", type: "text", required: false }] });
    await flush(); await flush();
    expect(api.answers).toHaveBeenCalledWith(expect.objectContaining({ job_id: "j1", lang: "tr", url: "https://a.example/" }));
    expect(ifr.of("answers")[0].items).toEqual([{ key: "q1", value: "Evet" }, { key: "q2", value: null }]);
    const v = lastView(panel);
    expect(v.totals).toMatchObject({ filled: 1, missing: 1, filesOk: 1 });
    expect(v.copyAnswers).toEqual([{ question: "Maaş", answer: "Konuşalım" }]);
    expect(v.coverLetter).toBe("Merhaba");
  });

  it("submit_observed -> observed once, edited -> saved-answers", async () => {
    const { r, panel, frame, api, env } = setup();
    const top = frame(3, 0, "https://a.example/");
    await r.panelMsg(panel, { type: "arm", tabId: 3, jobId: "j1" });
    const m = { v: 1, type: "submit_observed", url: "https://a.example/", ats: "lever", evidence: "submit_click", edited: [{ question: "Neden biz?", value: "Çünkü" }] };
    top.emit(m); top.emit(m);
    await flush(); await flush();
    expect(api.observed).toHaveBeenCalledTimes(1);
    expect(api.observed).toHaveBeenCalledWith({ job_id: "j1", url: "https://a.example/", company: "Örnek", title: "Backend", ats: "lever", evidence: "submit_click", via: "in_app" });
    expect(api.saveAnswers).toHaveBeenCalledWith([{ question: "Neden biz?", value: "Çünkü" }]);
    expect(lastView(panel).done).toEqual({ duplicate: false, via: "in_app" });
    expect(env.notify).toHaveBeenCalledWith(3, "done", expect.any(String), expect.any(String));
  });

  it("drops malformed engine messages and ignores ports without a tab", async () => {
    const { r, frame } = setup();
    const p = new P(PORT_NAME, { frameId: 0 });
    r.onConnect(p);
    expect(r.ports.size).toBe(0);
    const ifr = frame(1, 0, "https://a.example/");
    ifr.emit({ type: "hello" }); ifr.emit("x{"); ifr.emit({ v: 2, type: "hello", frame: { url: "u" } });
    expect(r.host(1).frames).toEqual({});
  });

  it("top navigation clears frames; webNavigation re-injects only armed tabs into new frames", async () => {
    const { r, panel, frame, env } = setup();
    const top = frame(4, 0, "https://a.example/");
    top.emit({ ...hello("https://a.example/"), frame: { url: "https://a.example/", top: true } });
    r.navCompleted(4, 6);
    expect(env.inject).not.toHaveBeenCalled();
    await r.panelMsg(panel, { type: "arm", tabId: 4 });
    env.inject.mockClear();
    r.navCompleted(4, 0); // bağlı çerçeve: tekrar enjeksiyon yok
    r.navCompleted(4, 6);
    expect(env.inject).toHaveBeenCalledTimes(1);
    expect(env.inject).toHaveBeenCalledWith(4, [6]);
    r.navCommitted(4, 0, "https://a.example/step2");
    expect(r.host(4).frames).toEqual({});
    expect(r.ports.get(4)?.size).toBe(0);
    expect(r.host(4).armed).toBe(true);
  });

  it("lookup falls back cleanly when the endpoint is missing", async () => {
    const api = mkApi({ lookup: vi.fn(() => fail(404)) as any });
    const { r, frame } = setup(api);
    frame(8, 0, "https://a.example/").emit({ ...hello("https://a.example/"), frame: { url: "https://a.example/", top: true } });
    await flush();
    expect(r.host(8).lookup).toBe("unsupported");
    expect(r.host(8).jobId).toBeNull();
  });

  it("lookup match loads the job context", async () => {
    const api = mkApi({ lookup: vi.fn(() => ok({ job_id: "j1" })) as any });
    const { r, frame } = setup(api);
    frame(9, 0, "https://a.example/").emit({ ...hello("https://a.example/"), frame: { url: "https://a.example/", top: true } });
    await flush(); await flush();
    expect(r.host(9).jobId).toBe("j1");
    expect(r.host(9).view().job?.title).toBe("Backend");
  });

  it("open creates a tab and arms it with the job", async () => {
    const { r, panel, env, frame } = setup();
    await r.panelMsg(panel, { type: "open", url: "https://boards.greenhouse.io/x/jobs/1", jobId: "j1" });
    expect(env.openTab).toHaveBeenCalledWith("https://boards.greenhouse.io/x/jobs/1");
    expect(r.host(7).armed).toBe(true);
    const f = frame(7, 0, "https://boards.greenhouse.io/x/jobs/1");
    f.emit(hello("https://boards.greenhouse.io/x/jobs/1"));
    expect(f.of("fill")[0].options).toEqual({});
  });
});

describe("gönder düğmesine yalnız kullanıcı basar", () => {
  it("eski onay mesajları yok sayılır, motora gönderim komutu gitmez", async () => {
    const { r, panel, frame } = setup(mkApi());
    const top = frame(1, 0, "https://www.linkedin.com/jobs/view/1");
    await r.panelMsg(panel, { type: "arm", tabId: 1, jobId: "j1" });
    top.emit({ v: 1, type: "easy_apply_ready", snapshot_hash: "h".repeat(64), summary: { steps: 1, fields_filled: 1 } });
    top.emit({ v: 1, type: "easy_apply_result", ok: true });
    await flush();
    await r.panelMsg(panel, { type: "approve", tabId: 1 } as any);
    const types = top.posted.map((m: any) => m.type);
    expect(types.every((t: string) => t === "fill" || t === "answers")).toBe(true);
    expect(lastView(panel).done).toBeNull();
  });
});
