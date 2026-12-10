import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { JSDOM } from "jsdom";
import { describe, expect, it } from "vitest";
import { batchSubmit, type BatchGate } from "../src/safe";
import { FILES, PROFILE, fillMsg, settle, setup } from "./helpers";

// Toplu başvuru: fill_result.complete ve batch_submit (WORKER_RULES "Toplu başvuru").
// Sahte kişi: Deniz Yılmaz (helpers.PROFILE).

const later = () => new Date(Date.now() + 3600_000).toISOString();
const BATCH = (over: Record<string, unknown> = {}) => ({ id: "b1", approved_at: new Date().toISOString(), auto_submit: true, expires_at: later(), token: "tok-1", ...over });
const REQ = { type: "batch_submit", batch_id: "b1", job_id: "j1", token: "tok-1" };

function page(extra = "", url?: string) {
  const html = `<html><body><form id="app" action="/apply" method="post">
    <label for="fn">First name *</label><input id="fn" name="first_name" required>
    <label for="ln">Last name *</label><input id="ln" name="last_name" required>
    <label for="em">Email *</label><input id="em" name="email" type="email" required>
    <label for="cv">Resume/CV *</label><input id="cv" name="resume" type="file" accept=".pdf">
    ${extra}
    <button type="button" id="other">Hmm</button>
    <button type="submit" id="go">Submit application</button>
  </form><a id="out" href="/elsewhere">Gönder</a></body></html>`;
  const c = setup(html, url);
  const submits: string[] = [];
  c.doc.addEventListener("submit", (e) => { submits.push(((e as any).submitter && (e as any).submitter.id) || "form"); e.preventDefault(); });
  const clicks: string[] = [];
  c.doc.addEventListener("click", (e) => clicks.push((e.target as Element).id));
  return { ...c, submits, clicks };
}

async function filled(extra = "", over: Record<string, unknown> = {}, url?: string) {
  const c = page(extra, url);
  const batch = "batch" in over ? over.batch : BATCH();
  const rest = { ...over };
  delete (rest as any).batch;
  c.t.deliver(fillMsg({ options: { easy_apply: false, batch }, ...rest }));
  await settle();
  return c;
}

const complete = (c: { t: any }) => c.t.last("fill_result").complete;

describe("fill_result.complete", () => {
  it("tam form: ok, engel yok", async () => {
    const c = await filled();
    expect(complete(c)).toEqual({ ok: true, blockers: [] });
  });

  it("batch olmadan da her fill_result'ta var", async () => {
    const c = await filled("", { batch: undefined });
    for (const r of c.t.of("fill_result")) expect(r.complete).toBeDefined();
  });

  it("zorunlu profil alanı boş: kısa Türkçe ad (Ülke)", async () => {
    const c = await filled(`<label for="co">Country *</label><input id="co" name="country" required>`, { profile: { ...PROFILE, country: "" } });
    expect(complete(c).ok).toBe(false);
    expect(complete(c).blockers).toContain("Ülke");
  });

  it("cevapsız zorunlu sorular sayılır (2 soru)", async () => {
    const c = await filled(`<label for="q1">Favori renginiz? *</label><textarea id="q1" name="q1" required></textarea>
      <label for="q2">En sevdiğiniz kitap? *</label><textarea id="q2" name="q2" required></textarea>
      <label for="q3">Opsiyonel not</label><textarea id="q3" name="q3"></textarea>`);
    expect(complete(c).blockers).toContain("2 soru");
  });

  it("işaretlenmemiş KVKK onayı engel; pazarlama kutusu engel değil ve işaretlenmez", async () => {
    const c = await filled(`<input type="checkbox" id="kv" name="kvkk"><label for="kv">KVKK aydınlatma metnini okudum</label>
      <input type="checkbox" id="nl" name="newsletter"><label for="nl">Subscribe to newsletter</label>`);
    expect(complete(c).blockers).toEqual(["KVKK onayı"]);
    expect((c.doc.querySelector("#kv") as HTMLInputElement).checked).toBe(false); // onay kullanıcının
    expect((c.doc.querySelector("#nl") as HTMLInputElement).checked).toBe(false);
  });

  it("zorunlu şartlar kutusu: Şartlar onayı", async () => {
    const c = await filled(`<input type="checkbox" id="tm" name="terms" required><label for="tm">I agree to the Terms *</label>`);
    expect(complete(c).blockers).toContain("Şartlar onayı");
  });

  it("zorunlu ön yazı (metin ya da dosya) ayrı engel: Ön yazı; isteğe bağlı engel değil", async () => {
    const noCl = { packet: { lang: "en", cover_letter: "", answers: [] } };
    const t = await filled(`<label for="cl">Cover letter *</label><textarea id="cl" name="cover_letter" required></textarea>`, noCl);
    expect(complete(t).blockers).toEqual(["Ön yazı"]);
    const f = await filled(`<label for="clf">Cover letter *</label><input id="clf" name="cover_letter_file" type="file" required>`, { ...noCl, files: FILES.filter((x: any) => x.kind === "cv") });
    expect(complete(f).blockers).toEqual(["Ön yazı"]);
    const o = await filled(`<label for="cl">Cover letter</label><textarea id="cl" name="cover_letter"></textarea>
      <label for="clf">Cover letter file</label><input id="clf" name="cover_letter_file" type="file">`, { ...noCl, files: FILES.filter((x: any) => x.kind === "cv") });
    expect(complete(o)).toEqual({ ok: true, blockers: [] });
    const filledCl = await filled(`<label for="cl">Cover letter *</label><textarea id="cl" name="cover_letter" required></textarea>`);
    expect(complete(filledCl)).toEqual({ ok: true, blockers: [] });
  });

  it("CV dosyası yok: CV dosyası", async () => {
    const c = await filled("", { files: [] });
    expect(complete(c).blockers).toContain("CV dosyası");
  });

  it("görünür reCAPTCHA / hCaptcha / Cloudflare: Doğrulama; görünmez reCAPTCHA engel değil", async () => {
    for (const x of [
      `<div class="g-recaptcha" data-sitekey="x"></div>`,
      `<iframe title="hCaptcha" src="https://newassets.hcaptcha.com/captcha/v1/x/static/hcaptcha.html"></iframe>`,
      `<div class="cf-turnstile" data-sitekey="x"></div>`,
      `<iframe src="https://www.google.com/recaptcha/api2/bframe?hl=tr"></iframe>`,
    ]) {
      const c = await filled(x);
      expect(complete(c).blockers, x).toContain("Doğrulama");
    }
    const inv = await filled(`<div class="g-recaptcha" data-size="invisible" data-sitekey="x"></div>
      <iframe src="https://www.google.com/recaptcha/api2/anchor?k=x&size=invisible"></iframe>`);
    expect(complete(inv)).toEqual({ ok: true, blockers: [] });
  });

  it("giriş duvarı: görünür şifre alanı ya da giriş adresi", async () => {
    const a = await filled(`<label for="pw">Password</label><input id="pw" type="password" name="password">`);
    expect(complete(a).blockers).toContain("Giriş");
    expect((a.doc.querySelector("#pw") as HTMLInputElement).value).toBe("");
    const b = await filled("", {}, "https://example.com/login?next=/apply");
    expect(complete(b).blockers).toContain("Giriş");
  });

  it("zorunlu TC ve şifre alanı: doldurulmaz, engel", async () => {
    const c = await filled(`<label for="tc">T.C. Kimlik No *</label><input id="tc" name="tckn" required>
      <label for="pw">Şifre *</label><input id="pw" type="password" name="sifre" required>`);
    expect(complete(c).blockers).toEqual(expect.arrayContaining(["TC kimlik", "Şifre", "Giriş"]));
    expect((c.doc.querySelector("#tc") as HTMLInputElement).value).toBe("");
    expect((c.doc.querySelector("#pw") as HTMLInputElement).value).toBe("");
  });

  it("form yokken: ok false", async () => {
    const c = setup(`<html><body><p>İlan metni</p></body></html>`);
    c.t.deliver(fillMsg({ options: { easy_apply: false, batch: BATCH() } }));
    await settle();
    expect(c.t.last("fill_result").complete).toMatchObject({ ok: false, blockers: ["Form yok"] });
  });
});

describe("batch_submit (motor)", () => {
  it("koşullar tamamsa yalnız formun gönder butonuna bir kez basar; sonuç, sonra submit_observed", async () => {
    const c = await filled();
    c.t.deliver(REQ);
    expect(c.t.last("batch_submit_result")).toEqual({ v: 1, type: "batch_submit_result", ok: true, reason: null });
    expect(c.submits).toEqual(["go"]);
    expect(c.clicks).not.toContain("other");
    expect(c.clicks).not.toContain("out");
    const types = c.t.sent.map((m: any) => m.type);
    const ri = types.lastIndexOf("batch_submit_result");
    const oi = types.indexOf("submit_observed");
    expect(oi).toBeGreaterThan(ri);
    expect(c.t.last("submit_observed")).toMatchObject({ evidence: "form_submit" });
  });

  it("ikinci kullanım reddedilir", async () => {
    const c = await filled();
    c.t.deliver(REQ);
    c.t.deliver(REQ);
    expect(c.t.last("batch_submit_result")).toMatchObject({ ok: false, reason: "token" });
    expect(c.submits).toEqual(["go"]);
  });

  it("auto_submit kapalı: basmaz", async () => {
    const c = await filled("", { batch: BATCH({ auto_submit: false }) });
    expect(complete(c).ok).toBe(true); // rapor yine gelir
    c.t.deliver(REQ);
    expect(c.t.last("batch_submit_result")).toMatchObject({ ok: false, reason: "auto_submit_off" });
    expect(c.submits).toEqual([]);
  });

  it("batch yok: basmaz", async () => {
    const c = await filled("", { batch: undefined });
    c.t.deliver(REQ);
    expect(c.t.last("batch_submit_result")).toMatchObject({ ok: false, reason: "no_batch" });
    expect(c.submits).toEqual([]);
  });

  it("süresi dolmuş onay: basmaz", async () => {
    const c = await filled("", { batch: BATCH({ expires_at: new Date(Date.now() - 1000).toISOString() }) });
    c.t.deliver(REQ);
    expect(c.t.last("batch_submit_result")).toMatchObject({ ok: false, reason: "expired" });
    const d = await filled("", { batch: BATCH({ expires_at: Math.floor(Date.now() / 1000) - 5 }) });
    d.t.deliver(REQ);
    expect(d.t.last("batch_submit_result")).toMatchObject({ ok: false, reason: "expired" });
    expect(c.submits).toEqual([]);
    expect(d.submits).toEqual([]);
  });

  it("parti kimliği uyuşmuyor ya da token yok: basmaz", async () => {
    const c = await filled();
    c.t.deliver({ ...REQ, batch_id: "b2" });
    expect(c.t.last("batch_submit_result")).toMatchObject({ ok: false, reason: "batch_mismatch" });
    c.t.deliver({ ...REQ, token: "baska-token" });
    expect(c.t.last("batch_submit_result")).toMatchObject({ ok: false, reason: "token" });
    c.t.deliver({ ...REQ, token: "" });
    expect(c.t.last("batch_submit_result")).toMatchObject({ ok: false, reason: "bad_request" });
    expect(c.submits).toEqual([]);
  });

  it("eksik alan: basmaz", async () => {
    const c = await filled(`<label for="co">Country *</label><input id="co" name="country" required>`, { profile: { ...PROFILE, country: "" } });
    c.t.deliver(REQ);
    expect(c.t.last("batch_submit_result")).toMatchObject({ ok: false, reason: "incomplete" });
    expect(c.submits).toEqual([]);
  });

  it("captcha sonradan görünür: basmaz", async () => {
    const c = await filled();
    const cap = c.doc.createElement("div");
    cap.className = "g-recaptcha";
    c.doc.body.appendChild(cap);
    await settle();
    c.t.deliver(REQ);
    expect(c.t.last("batch_submit_result")).toMatchObject({ ok: false, reason: "incomplete" });
    expect(c.submits).toEqual([]);
  });

  it("son fill'den sonra kullanıcı değişikliği: basmaz", async () => {
    const c = await filled();
    const fn = c.doc.querySelector("#fn") as HTMLInputElement;
    fn.value = "Deniz Ali";
    fn.dispatchEvent(new c.w.Event("input", { bubbles: true }));
    c.t.deliver(REQ);
    expect(c.t.last("batch_submit_result")).toMatchObject({ ok: false, reason: "changed" });
    expect(c.submits).toEqual([]);
  });

  it("olaysız sayfa değişikliği (karma): basmaz", async () => {
    const c = await filled();
    (c.doc.querySelector("#ln") as HTMLInputElement).value = "Başka";
    c.t.deliver(REQ);
    expect(c.t.last("batch_submit_result")).toMatchObject({ ok: false, reason: "changed" });
    expect(c.submits).toEqual([]);
  });

  it("yeni fill değişmemişliği yeniler", async () => {
    const c = await filled();
    const fn = c.doc.querySelector("#fn") as HTMLInputElement;
    fn.dispatchEvent(new c.w.Event("change", { bubbles: true }));
    c.t.deliver(fillMsg({ options: { easy_apply: false, batch: BATCH() } }));
    await settle();
    c.t.deliver(REQ);
    expect(c.t.last("batch_submit_result")).toMatchObject({ ok: true });
    expect(c.submits).toEqual(["go"]);
  });

  it("çok adımlı formda son adım değilken basmaz", async () => {
    const c = await filled(`<button type="button" id="nx">Next</button>`);
    c.t.deliver(REQ);
    expect(c.t.last("batch_submit_result")).toMatchObject({ ok: false, reason: "not_final_step" });
    expect(c.submits).toEqual([]);
  });

  it("LinkedIn'de çalışmaz (yalnız Easy Apply yolu)", async () => {
    const c = await filled("", {}, "https://www.linkedin.com/jobs/view/4000000001/");
    c.t.deliver(REQ);
    expect(c.t.last("batch_submit_result")).toMatchObject({ ok: false, reason: "linkedin_easy_apply_only" });
    expect(c.submits).toEqual([]);
  });
});

describe("batchSubmit (safe.ts): yalnız formun kendi gönder butonu", () => {
  function gateFor(html: string, over: Partial<BatchGate> = {}) {
    const dom = new JSDOM(`<html><body>${html}</body></html>`, { url: "https://example.com/apply" });
    const d = dom.window.document;
    const submits: string[] = [];
    const clicks: string[] = [];
    d.addEventListener("submit", (e) => { submits.push(((e as any).submitter && (e as any).submitter.id) || "form"); e.preventDefault(); });
    d.addEventListener("click", (e) => clicks.push((e.target as Element).id));
    const gate: BatchGate = {
      batch: BATCH() as any, linkedin: false, final: true, readyHash: "h", dirty: false, used: false,
      recompute: () => "h", complete: () => ({ ok: true, blockers: [] }),
      container: () => d.querySelector("form"),
      submitButtons: () => Array.from(d.querySelectorAll("button, input[type=submit], a")) as HTMLElement[],
      ...over,
    };
    return { d, gate, submits, clicks };
  }
  const REQ0 = { batch_id: "b1", job_id: "j1", token: "tok-1" };
  const FORM = (inner: string, after = "") => `<form><input name="a" value="x"><input name="b" value="y">${inner}</form>${after}`;

  it("kapı koşulları", () => {
    const cases: [Partial<BatchGate>, string][] = [
      [{ batch: null }, "no_batch"],
      [{ batch: BATCH({ auto_submit: false }) as any }, "auto_submit_off"],
      [{ batch: BATCH({ expires_at: Date.now() - 1 }) as any }, "expired"],
      [{ dirty: true }, "changed"],
      [{ final: false }, "not_final_step"],
      [{ complete: () => ({ ok: false, blockers: ["Doğrulama"] }) }, "incomplete"],
      [{ readyHash: null }, "not_ready"],
      [{ recompute: () => "z" }, "changed"],
      [{ linkedin: true }, "linkedin_easy_apply_only"],
      [{ used: true }, "token"],
      [{ batch: BATCH({ token: "baska" }) as any }, "token"],
      [{ container: () => null }, "no_form"],
    ];
    for (const [over, reason] of cases) {
      const g = gateFor(FORM(`<button type="submit" id="go">Submit application</button>`), over);
      expect(batchSubmit(REQ0, g.gate), reason).toBe(reason);
      expect(g.submits).toEqual([]);
      expect(g.clicks).toEqual([]);
    }
  });

  it("tek kullanım", () => {
    const g = gateFor(FORM(`<button type="submit" id="go">Submit application</button>`));
    expect(batchSubmit(REQ0, g.gate)).toBeNull();
    expect(batchSubmit(REQ0, g.gate)).toBe("token");
    expect(g.submits).toEqual(["go"]);
  });

  it("form dışındaki gönder butonu/bağlantısı basılmaz", () => {
    const g = gateFor(FORM(`<button type="button" id="x">Hmm</button>`, `<button id="outside">Gönder</button><a id="ln" href="/x">Başvur</a>`));
    expect(batchSubmit(REQ0, g.gate)).toBe("no_submit_button");
    expect(g.clicks).toEqual([]);
    expect(g.submits).toEqual([]);
  });

  it("birden çok gönder butonu: belirsiz, basılmaz", () => {
    const g = gateFor(FORM(`<button type="submit" id="a1">Submit</button><button type="submit" id="a2">Başvur</button>`));
    expect(batchSubmit(REQ0, g.gate)).toBe("ambiguous_submit");
    expect(g.submits).toEqual([]);
    expect(g.gate.used).toBe(false);
  });

  it("ileri/bilinmeyen butonlar gönderim için kullanılmaz", () => {
    const g = gateFor(FORM(`<button type="submit" id="n">Next</button><button type="button" id="o">Hmm</button>`));
    expect(batchSubmit(REQ0, g.gate)).toBe("no_submit_button");
    expect(g.clicks).toEqual([]);
  });

  it("geçersiz form (tarayıcı doğrulaması): basılmaz, hak harcanmaz", () => {
    const g = gateFor(`<form><input name="a" required><button type="submit" id="go">Submit</button></form>`);
    expect(batchSubmit(REQ0, g.gate)).toBe("invalid_form");
    expect(g.gate.used).toBe(false);
    expect(g.submits).toEqual([]);
  });

  it("JS ile gönderen (type=button) form içi gönder butonu: yalnız o tıklanır", () => {
    const g = gateFor(FORM(`<button type="button" id="js">Başvuruyu gönder</button><button type="button" id="o">Hmm</button>`));
    expect(batchSubmit(REQ0, g.gate)).toBeNull();
    expect(g.clicks).toEqual(["js"]);
  });
});

describe("statik tarama: toplu gönderim", () => {
  const SRC = resolve(__dirname, "../src");
  it("engine.ts gönderimi yalnız safe.batchSubmit üzerinden ister", () => {
    const code = readFileSync(resolve(SRC, "engine.ts"), "utf8");
    expect(code).not.toMatch(/requestSubmit|\.submit\(|\.click\(/);
    expect(code.match(/batchSubmit\(/g)).toHaveLength(1);
  });
  it("complete.ts olay üretmez, sayfaya yazmaz", () => {
    const code = readFileSync(resolve(SRC, "complete.ts"), "utf8");
    expect(code).not.toMatch(/\.click\(|requestSubmit|dispatchEvent|writeValue|\.value\s*=|\.checked\s*=/);
  });
  it("FILES yardımcısı sahte", () => { expect(FILES[0].name).toMatch(/Deniz/); });
});
