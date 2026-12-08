import { describe, expect, it } from "vitest";
import { drain, fillMsg, fixture, settle, setup } from "./helpers";

const val = (doc: Document, sel: string) => (doc.querySelector(sel) as HTMLInputElement).value;
const files = (doc: Document, sel: string) => Array.from((doc.querySelector(sel) as HTMLInputElement).files || []).map((f) => f.name);

async function run(name: string, url = "http://localhost/f", over = {}) {
  const ctx = setup(fixture(name), url);
  ctx.t.deliver(fillMsg(over));
  await drain(ctx.e);
  return { ...ctx, r: ctx.t.last("fill_result"), hello: ctx.t.of("hello").filter((h) => h.form).pop() };
}

describe("gerçek fixture'lar", () => {
  it("Greenhouse (gitlab)", async () => {
    const { doc, r, hello } = await run("greenhouse_gitlab.html");
    expect(hello.ats).toBe("greenhouse");
    expect(val(doc, "#first_name")).toBe("Deniz");
    expect(val(doc, "#last_name")).toBe("Yılmaz");
    expect(val(doc, "#email")).toBe("deniz.yilmaz@example.com");
    expect(val(doc, "#phone")).toBe("+90 555 000 00 00");
    expect(files(doc, "#resume")).toEqual(["Deniz_Yilmaz_CV.pdf"]);
    expect(files(doc, "#cover_letter")).toEqual(["Deniz_Yilmaz_On_Yazi.pdf"]);
    expect(val(doc, "#country")).toBe(""); // react-select: yazılmaz
    expect(r.missing.length).toBeGreaterThan(3);
  });
  it("Lever (spotify)", async () => {
    const { doc, r, hello } = await run("lever_spotify.html");
    expect(hello.ats).toBe("lever");
    expect(val(doc, "input[name=name]")).toBe("Deniz Yılmaz");
    expect(val(doc, "input[name=email]")).toBe("deniz.yilmaz@example.com");
    expect(val(doc, "input[name=org]")).toBe("Örnek Yazılım A.Ş.");
    expect(val(doc, 'input[name="urls[LinkedIn]"]')).toContain("linkedin.com/in/");
    expect(val(doc, 'input[name="urls[Other]"]')).toBe("");
    expect(files(doc, "input[name=resume]")).toEqual(["Deniz_Yilmaz_CV.pdf"]);
    expect(r.skipped.find((s: any) => s.reason === "marketing")).toBeTruthy();
  });
  it("Ashby (linear)", async () => {
    const { doc, r, hello } = await run("ashby_linear.html");
    expect(hello.ats).toBe("ashby");
    expect(val(doc, '[name="_systemfield_name"]')).toBe("Deniz Yılmaz");
    expect(val(doc, '[name="_systemfield_email"]')).toBe("deniz.yilmaz@example.com");
    expect(r.files.filter((f: any) => f.ok)).toHaveLength(1); // "CV'den doldur" alanına yüklenmez
    expect(r.filled.find((f: any) => f.label === "Cover letter").source).toBe("packet");
  });
  it("Workable (skroutz)", async () => {
    const { doc, r, hello } = await run("workable_skroutz.html");
    expect(hello.ats).toBe("workable");
    expect(val(doc, "input[name=firstname]")).toBe("Deniz");
    expect(val(doc, "input[name=lastname]")).toBe("Yılmaz");
    expect(r.files[0].ok).toBe(true);
    expect(r.missing).toHaveLength(0);
  });
  it.each([
    ["tr_kodrob.html", "Ad Soyad", "Deniz Yılmaz"],
    ["tr_defsoft.html", "Ad Soyad", "Deniz Yılmaz"],
    ["tr_dabnet.html", "Ad", "Deniz"],
    ["tr_ngmacro.html", "Adınız Soyadınız", "Deniz Yılmaz"],
    ["tr_solutech.html", "Soyad", "Yılmaz"],
  ])("Türk firma CV formu %s (genel eşleme)", async (name, label, want) => {
    const { doc, r, hello } = await run(name, "http://localhost/f", { packet: { lang: "tr", cover_letter: "Merhaba.", answers: [] } });
    expect(hello.ats).toBeNull();
    const f = r.filled.find((x: any) => x.label === label);
    expect(f).toBeTruthy();
    expect((doc.querySelector(`[data-tph-key="${f.key}"]`) as HTMLInputElement).value).toBe(want);
    expect(r.files.some((x: any) => x.kind === "cv" && x.ok)).toBe(true);
  });
  it("kodrob: bal küpü (gizli Website) doldurulmaz, KVKK onayı kullanıcıya kalır", async () => {
    const { doc, r } = await run("tr_kodrob.html");
    expect(val(doc, "#Website")).toBe("");
    const kvkk = r.missing.find((m: any) => /Aydınlatma/.test(m.label));
    expect(kvkk.type).toBe("checkbox");
  });
});

describe("sentetik fixture'lar (gerçek sitede doğrulanmadı)", () => {
  it("SmartRecruiters: iki adım, pazarlama kutusu kaldırılır, ileri butonu", async () => {
    const c = setup(fixture("smartrecruiters_synthetic.html"), "http://localhost/sr", true);
    c.t.deliver(fillMsg({ saved_answers: [{ question: "Do you require visa sponsorship?", value: "No" }] }));
    expect(c.t.last("hello").ats).toBe("smartrecruiters");
    expect(val(c.doc, "#confirm-email-input")).toBe("deniz.yilmaz@example.com");
    expect((c.doc.querySelector("#talent-pool") as HTMLInputElement).checked).toBe(false);
    await settle();
    expect(c.w.__step).toBe(2);
    expect((c.doc.querySelector("input[name=visa][value=no]") as HTMLInputElement).checked).toBe(true);
    expect(c.t.last("step")).toMatchObject({ final: true });
    expect(c.w.__submitted).toBeUndefined();
  });
  it("Workday: Save and Continue ile adımlar, şifre atlanır, posta kodu", async () => {
    const c = setup(fixture("workday_synthetic.html"), "http://localhost/wd", true);
    c.t.deliver(fillMsg());
    expect(c.t.last("hello").ats).toBe("workday");
    expect(val(c.doc, "#wd-fn")).toBe("Deniz");
    expect(val(c.doc, "#wd-pc")).toBe("34000");
    expect(val(c.doc, "#wd-pass")).toBe("");
    expect(c.t.of("fill_result")[0].skipped.find((s: any) => s.reason === "sensitive")).toBeTruthy();
    await settle();
    expect(files(c.doc, "#wd-file")).toEqual(["Deniz_Yilmaz_CV.pdf"]);
    await settle();
    expect(c.w.__step).toBe(3);
    expect(c.t.last("step")).toEqual({ v: 1, type: "step", index: 3, total: 3, final: true });
    expect(c.w.__submitted).toBeUndefined();
  });
  it("Kariyer.net: TC atlanır, kampanya kutusu kaldırılır, sorular sunucuya", () => {
    const c = setup(fixture("kariyernet_synthetic.html"), "http://localhost/kn", true);
    c.t.deliver(fillMsg({ packet: { lang: "tr", cover_letter: "Merhaba, ilgimle.", answers: [] } }));
    expect(c.t.last("hello").ats).toBe("kariyernet");
    expect(c.t.last("hello").form.fields.find((f: any) => /TC/.test(f.label))).toBeUndefined();
    expect(val(c.doc, "#kn-cover")).toBe("Merhaba, ilgimle.");
    expect(val(c.doc, "#kn-tc")).toBe("");
    expect((c.doc.querySelector("input[name=iys]") as HTMLInputElement).checked).toBe(false);
    const q = c.t.last("questions").items;
    expect(q.map((x: any) => x.label)).toEqual(expect.arrayContaining(["Maaş beklentiniz nedir? (Net, TL)", "Askerlik durumunuz nedir?"]));
    const ask = q.find((x: any) => /Askerlik/.test(x.label));
    expect(ask.options).toEqual(["Yapıldı", "Muaf", "Tecilli"]);
    c.t.deliver({ type: "answers", items: [{ key: ask.key, value: "Muaf" }, { key: q[0].key, value: null }] });
    expect((c.doc.querySelector("input[name=q2][value='2']") as HTMLInputElement).checked).toBe(true);
    expect(c.w.__submitted).toBeUndefined();
  });
  it("Youthall: Devam ile ilerler, bülten işaretlenmez, Başvuruyu Tamamla'ya basılmaz", async () => {
    const c = setup(fixture("youthall_synthetic.html"), "http://localhost/yh", true);
    c.t.deliver(fillMsg({ packet: { lang: "tr", answers: [{ question: "Neden bu şirkette çalışmak istiyorsunuz?", answer: "Ürünlerinizi kullanıyorum." }] } }));
    expect(c.t.last("hello").ats).toBe("youthall");
    expect(val(c.doc, "#yh-why")).toBe("Ürünlerinizi kullanıyorum.");
    expect(val(c.doc, "#yh-grad")).toBe("2024");
    await settle();
    expect(c.w.__step).toBe(2);
    expect(files(c.doc, "#yh-cv")).toEqual(["Deniz_Yilmaz_CV.pdf"]);
    expect((c.doc.querySelector("input[name=newsletter]") as HTMLInputElement).checked).toBe(false);
    expect(c.t.last("step")).toMatchObject({ index: 2, total: 2, final: true });
    expect(c.w.__submitted).toBeUndefined();
  });
});
