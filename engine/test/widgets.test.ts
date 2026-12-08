import { describe, expect, it, vi } from "vitest";
import { drain, fillMsg, fixture, settle, setup } from "./helpers";

describe("özel açılır listeler, buton grupları, shadow DOM", () => {
  it("Greenhouse (gerçek): react-select soruları select olarak görünür, dosya etiketleri anlamlı", async () => {
    const c = setup(fixture("greenhouse_gitlab.html"), "http://localhost/gh");
    const f = c.t.last("hello").form;
    const q = f.fields.find((x: any) => x.label === "What is your current country of residence?");
    expect(q).toMatchObject({ type: "select", required: true });
    expect(f.file_inputs.map((x: any) => x.label)).toEqual(expect.arrayContaining(["Resume/CV", "Cover Letter"]));
  });

  it("Ashby (gerçek): evet/hayır butonları radio sorusu; kayıtlı cevapla doğru butona basılır, form gönderilmez", async () => {
    const c = setup(fixture("ashby_linear.html"), "http://localhost/ash");
    const q = c.t.last("hello").form.fields.find((x: any) => /EU or equivalent/.test(x.label));
    expect(q).toMatchObject({ type: "radio", options: ["Yes", "No"], required: true });
    expect(c.t.last("hello").form.fields.filter((x: any) => x.type === "checkbox" && /EU/.test(x.label))).toHaveLength(0);
    const clicked: string[] = [];
    let submits = 0;
    c.doc.addEventListener("click", (e) => clicked.push((e.target as HTMLElement).textContent || ""), true);
    c.doc.addEventListener("submit", () => submits++, true);
    c.t.deliver(fillMsg({ saved_answers: [{ question: "Are you based in a EU or equivalent timezone?", value: "Yes" }] }));
    await drain(c.e);
    expect(clicked).toEqual(["Yes"]); // statik kopyada React yok: basıldı ama işaretlenmedi -> missing kalır
    expect(submits).toBe(0);
  });

  it("react-select + ARIA combobox + evet/hayır (gerçek React)", async () => {
    const c = setup(fixture("react_select_synthetic.html"), "http://localhost/rs", true);
    await settle(20);
    const h = c.t.of("hello").filter((m) => m.form).pop();
    expect(h.form.fields.map((x: any) => `${x.type}:${x.label}`)).toEqual([
      "text:First Name", "email:Email", "select:What is your current country of residence?",
      "select:Will you now or in the future require sponsorship?", "select:Favourite office pet?",
      "select:Seniority level", "radio:Are you based in a EU or equivalent timezone?",
    ]);
    c.t.deliver(fillMsg({ saved_answers: [
      { question: "Will you now or in the future require sponsorship?", value: "No" },
      { question: "Seniority level", value: "Senior" },
      { question: "Are you based in a EU or equivalent timezone?", value: "Yes" },
    ] }));
    await drain(c.e);
    const text = (sel: string) => (c.doc.querySelector(sel)?.textContent || "").trim();
    // jsdom + React yük altında yavaş olabilir: sonuç oturana kadar bekle (gerçek Chromium e2e ayrıca denetler)
    await vi.waitFor(() => expect(Array.from(c.doc.querySelectorAll(".select__single-value")).map((x) => x.textContent)).toEqual(["Turkey", "No"]), { timeout: 10000, interval: 100 });
    expect(text("#application-form .select__single-value")).toBe("Turkey"); // profil: Türkiye -> eş anlamlı
    expect(text("#level")).toBe("Senior");
    expect(c.doc.querySelector("button[aria-pressed=true]")?.textContent).toBe("Yes");
    const q = c.t.of("questions").flatMap((m) => m.items);
    const pets = q.find((x: any) => x.label === "Favourite office pet?");
    expect(pets).toMatchObject({ type: "select", options: ["Cat", "Dog"] });
    c.t.deliver({ type: "answers", items: [{ key: pets.key, value: "Dog" }] });
    await drain(c.e);
    await vi.waitFor(() => expect(c.doc.querySelectorAll(".select__single-value")).toHaveLength(3), { timeout: 10000, interval: 100 });
    expect(Array.from(c.doc.querySelectorAll(".select__single-value")).map((x) => x.textContent)).toEqual(["Turkey", "No", "Dog"]);
    const r = c.t.last("fill_result");
    expect(r.filled.find((x: any) => x.label === "Favourite office pet?").source).toBe("server");
    expect(c.w.__submitted).toBeUndefined();
    expect([c.doc.body, null]).toContain(c.doc.activeElement);
  });

  it("açılır listede eşleşmeyen değer seçilmez (birebir/normalize)", async () => {
    const c = setup(fixture("react_select_synthetic.html"), "http://localhost/rs", true);
    await settle(20);
    c.t.deliver(fillMsg({ profile: { first_name: "Deniz", country: "Germanyland" }, saved_answers: [{ question: "Seniority level", value: "Sen" }] }));
    await drain(c.e);
    expect(c.doc.querySelectorAll(".select__single-value")).toHaveLength(0);
    expect((c.doc.querySelector("#level")?.textContent || "").trim()).toBe("Select...");
    const missing = c.t.last("fill_result").missing.map((m: any) => m.label);
    expect(missing).toEqual(expect.arrayContaining(["What is your current country of residence?", "Seniority level"]));
  });

  it("açık shadow root içindeki form doldurulur, kapalı kapsam dışı", async () => {
    const c = setup(fixture("shadow_synthetic.html"), "http://localhost/sh", true);
    await settle(10);
    const h = c.t.of("hello").filter((m) => m.form).pop();
    expect(h.form.fields.map((x: any) => x.label)).toEqual(["First name", "Last name", "Email address", "Why do you want to join?"]);
    expect(JSON.stringify(c.t.sent)).not.toContain("Closed field");
    c.t.deliver(fillMsg());
    const sr = (c.doc.querySelector("apply-form") as any).shadowRoot;
    expect(sr.getElementById("fn").value).toBe("Deniz");
    expect(sr.getElementById("em").value).toBe("deniz.yilmaz@example.com");
    expect(sr.getElementById("cv").files[0].name).toBe("Deniz_Yilmaz_CV.pdf");
    expect(c.w.__closedInput.value).toBe("");
    // shadow içindeki form gönderimi gözlenir
    sr.getElementById("f").dispatchEvent(new c.w.Event("submit", { bubbles: true, cancelable: true }));
    expect(c.t.last("submit_observed").evidence).toBe("form_submit");
  });

  it("Greenhouse (gerçek): react-select sarı işareti görünür kontrolde; tercih edilen ad profilden", async () => {
    const c = setup(fixture("greenhouse_gitlab.html"), "http://localhost/gh");
    c.t.deliver(fillMsg());
    await drain(c.e);
    const input = c.doc.getElementById("question_38115715002")!;
    const ctl = input.closest(".select__control") as HTMLElement;
    expect(ctl.getAttribute("data-tph-missing")).not.toBeNull();
    expect(ctl.style.outline).toMatch(/solid/);
    expect(input.hasAttribute("data-tph-missing")).toBe(false);
    const pref = c.t.last("fill_result").filled.find((f: any) => /name you'd prefer/i.test(f.label));
    expect(pref).toBeTruthy();
    expect((c.doc.querySelector(`[data-tph-key="${pref.key}"]`) as HTMLInputElement).value).toBe("Deniz");
    const r = c.t.last("fill_result");
    expect(JSON.stringify(r.missing)).not.toContain('"Attach"');
    expect(r.filled.map((f: any) => f.label)).toEqual(expect.arrayContaining(["Resume/CV", "Cover Letter"]));
  });

  it("tercih edilen ad soruları (EN/TR) first_name ile dolar", () => {
    const c = setup(`<form><label for="a">Preferred name</label><input id="a"><label for="b">Tercih ettiğiniz ad</label><input id="b">
      <label for="c">Email</label><input id="c"></form>`);
    c.t.deliver(fillMsg());
    expect((c.doc.querySelector("#a") as HTMLInputElement).value).toBe("Deniz");
    expect((c.doc.querySelector("#b") as HTMLInputElement).value).toBe("Deniz");
  });

  it("doldurma sonrası odak doldurulan alanda kalmaz", () => {
    const c = setup(`<form><label for="a">First name</label><input id="a"><label for="b">Email</label><input id="b"></form>`);
    c.t.deliver(fillMsg());
    expect(c.doc.activeElement).toBe(c.doc.body);
  });
});
