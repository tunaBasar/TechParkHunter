import { describe, expect, it } from "vitest";
import { fillMsg, settle, setup } from "./helpers";

const HTML = `<form id="f"><label for="fn">First name</label><input id="fn">
<label for="em">Email</label><input id="em" type="email">
<label for="why">Why do you want to work with us?</label><textarea id="why"></textarea>
<label for="pw">Password</label><input id="pw" type="password">
<label for="tc">TC Kimlik No</label><input id="tc" name="tckn">
<label for="cv">Resume</label><input id="cv" type="file">
<button type="submit">Submit application</button></form>`;

function type(c: any, sel: string, v: string) {
  const el = c.doc.querySelector(sel);
  el.value = v;
  el.dispatchEvent(new c.w.Event("input", { bubbles: true }));
}

describe("gönderim gözlemi", () => {
  it("form submit -> submit_observed; edited yalnız değişen/kullanıcı metinleri", () => {
    const c = setup(HTML);
    c.t.deliver(fillMsg());
    expect((c.doc.querySelector("#pw") as HTMLInputElement).value).toBe("");
    expect(c.t.last("fill_result").skipped.filter((s: any) => s.reason === "sensitive").map((s: any) => s.label)).toEqual(["Password", "TC Kimlik No"]);
    type(c, "#em", "deniz.is@example.com");
    type(c, "#why", "Ekibinizin açık kaynak çalışmaları.");
    type(c, "#pw", "gizli-sifre");
    type(c, "#tc", "12345678901");
    c.doc.getElementById("f")!.dispatchEvent(new c.w.Event("submit", { bubbles: true, cancelable: true }));
    const o = c.t.of("submit_observed");
    expect(o).toHaveLength(1);
    expect(o[0].evidence).toBe("form_submit");
    expect(o[0].edited).toEqual([
      { question: "Email", value: "deniz.is@example.com" },
      { question: "Why do you want to work with us?", value: "Ekibinizin açık kaynak çalışmaları." },
    ]);
    expect(JSON.stringify(o)).not.toContain("gizli-sifre");
    expect(JSON.stringify(o)).not.toContain("12345678901");
  });

  it("başarı metni (TR) -> success_text", async () => {
    const c = setup(HTML);
    c.t.deliver(fillMsg());
    c.doc.body.insertAdjacentHTML("beforeend", "<div>Başvurunuz alınmıştır, teşekkürler!</div>");
    await settle();
    expect(c.t.last("submit_observed").evidence).toBe("success_text");
  });

  it("URL değişimi (teşekkür sayfası) -> url_change", async () => {
    const c = setup(HTML);
    c.t.deliver(fillMsg());
    c.w.history.pushState({}, "", "/apply/thank-you");
    c.doc.body.insertAdjacentHTML("beforeend", "<p>.</p>");
    await settle();
    expect(c.t.last("submit_observed").evidence).toBe("url_change");
  });

  it("form görülmeden gözlem yok; yükte zaten var olan başarı metni sayılmaz", async () => {
    const c = setup("<p>Thank you for applying!</p><form><input></form>");
    c.doc.body.insertAdjacentHTML("beforeend", "<p>x</p>");
    await settle();
    expect(c.t.of("submit_observed")).toHaveLength(0);
  });
});

describe("bilinmeyen soru akışı ve kaynak sırası", () => {
  it("profil > kayıtlı > paket > sunucu; cevapsız soru boş + sarı", () => {
    const html = `<form><label for="a">Email</label><input id="a">
      <label for="b">What is your notice period?</label><input id="b">
      <label for="c">Why do you want to join us?</label><textarea id="c"></textarea>
      <label for="d">Favourite programming language?</label><input id="d">
      <label for="e">Anything else?</label><input id="e"></form>`;
    const c = setup(html);
    c.t.deliver(fillMsg({
      saved_answers: [{ id: 1, question: "What is your notice period", value: "1 ay" }, { id: 2, question: "Email", value: "kayitli@example.com" }],
      packet: { lang: "en", answers: [{ question: "Why do you want to join us?", answer: "Ürününüzü seviyorum." }, { question: "What is your notice period?", answer: "2 ay" }] },
    }));
    const r = c.t.last("fill_result");
    const src = Object.fromEntries(r.filled.map((f: any) => [f.label, f.source]));
    expect(src).toEqual({ Email: "profile", "What is your notice period?": "saved", "Why do you want to join us?": "packet" });
    expect((c.doc.querySelector("#a") as HTMLInputElement).value).toBe("deniz.yilmaz@example.com");
    expect((c.doc.querySelector("#b") as HTMLInputElement).value).toBe("1 ay");
    const q = c.t.last("questions").items;
    expect(q.map((x: any) => x.label)).toEqual(["Favourite programming language?", "Anything else?"]);
    c.t.deliver({ type: "answers", items: [{ key: q[0].key, value: "TypeScript" }, { key: q[1].key, value: null }] });
    const r2 = c.t.last("fill_result");
    expect(r2.filled.find((f: any) => f.label === "Favourite programming language?").source).toBe("server");
    expect(r2.missing.map((m: any) => m.label)).toEqual(["Anything else?"]);
    const e = c.doc.querySelector("#e") as HTMLInputElement;
    expect(e.value).toBe("");
    expect(e.style.outline).toMatch(/solid/);
    expect(c.t.of("questions")).toHaveLength(1); // aynı soru ikinci kez sorulmaz
  });

  it("accept uyuşmazsa dosya atlanır ve missing'e düşer", () => {
    const c = setup(`<form><label for="n">Name</label><input id="n"><label for="cv">CV</label><input id="cv" type="file" accept=".docx" required></form>`);
    c.t.deliver(fillMsg());
    const r = c.t.last("fill_result");
    expect(r.files).toEqual([{ key: expect.any(String), kind: "cv", ok: false }]);
    expect(r.missing.map((m: any) => m.label)).toEqual(["CV"]);
  });

  it("işaretli pazarlama kutusu kaldırılır, işaretsiz bırakılır", () => {
    const c = setup(`<form><label for="n">Name</label><input id="n"><label for="m">Email</label><input id="m">
      <label><input type="checkbox" id="nl" checked> Subscribe to our newsletter</label>
      <label><input type="checkbox" id="sms"> SMS ile kampanya bildirimleri</label></form>`);
    c.t.deliver(fillMsg());
    expect((c.doc.querySelector("#nl") as HTMLInputElement).checked).toBe(false);
    expect((c.doc.querySelector("#sms") as HTMLInputElement).checked).toBe(false);
    expect(c.t.last("fill_result").skipped.map((s: any) => s.reason)).toEqual(["marketing", "marketing"]);
  });

  it("React tarzı değer izleyici: yerel setter + input olayı", () => {
    const c = setup(`<form><label for="n">First name</label><input id="n"><label for="l">Last name</label><input id="l"></form>`);
    const el = c.doc.querySelector("#n") as HTMLInputElement;
    // React'in yaptığı gibi örnek üzerinde value izleyicisi: doğrudan atama izleyiciyi günceller, olay "değişmedi" sanır.
    let tracked = "";
    Object.defineProperty(el, "value", { configurable: true, get() { return tracked; }, set(v) { tracked = v; } });
    const seen: string[] = [];
    el.addEventListener("input", () => seen.push("input"));
    el.addEventListener("change", () => seen.push("change"));
    c.t.deliver(fillMsg());
    expect(seen).toEqual(["input", "change"]);
    expect(tracked).toBe(""); // örnek setter'ı atlandı -> prototip setter'ı kullanıldı
    delete (el as any).value;
    expect(el.value).toBe("Deniz");
  });
});
