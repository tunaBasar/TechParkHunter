import { describe, expect, it } from "vitest";
import { fillMsg, setup } from "./helpers";

const HTML = `<form><label for="fn">First name</label><input id="fn" name="fn">
<div id="box"><label for="q">Why this role?</label><input id="q" name="q" required></div>
<button type="submit">Submit application</button></form>`;

const tick = (ms = 20) => new Promise((r) => setTimeout(r, ms));

describe("cevap isteği döngüsü (Greenhouse job-boards regresyonu)", () => {
  it("alan yeniden çizilip anahtarı değişse de aynı soru yeniden sorulmaz; değer geri alınırsa en çok 3 yazma", async () => {
    const { t, $, doc } = setup(HTML);
    t.deliver(fillMsg());
    expect(t.of("questions")).toHaveLength(1);
    const key = t.last("questions").items[0].key;
    // React yeniden çizimi: aynı soru yeni bir öğeyle (yeni data-tph-key)
    for (let i = 0; i < 5; i++) {
      doc.getElementById("box")!.innerHTML = `<label for="q">Why this role?</label><input id="q" name="q" required>`;
      await tick();
    }
    expect(t.of("questions")).toHaveLength(1); // cevap uçuştayken ve sonrasında tek istek
    t.deliver({ type: "answers", items: [{ key, value: "Backend işleri ilgimi çekiyor." }] });
    expect($("#q").value).toBe("Backend işleri ilgimi çekiyor.");
    // yeniden çizim: cevap önbellekten, yeni istek yok
    doc.getElementById("box")!.innerHTML = `<label for="q">Why this role?</label><input id="q" name="q" required>`;
    await tick();
    expect($("#q").value).toBe("Backend işleri ilgimi çekiyor.");
    // React değeri sürekli siler: yazma sınırı, istek yok
    for (let i = 0; i < 6; i++) { $("#q").value = ""; $("#q").setAttribute("class", "x" + i); await tick(); }
    expect(t.of("questions")).toHaveLength(1);
  });

  it("uçuşta istek varken yeni sorular sıraya girer; sayfa başına en çok 2 istek", async () => {
    const { t, doc } = setup(HTML);
    t.deliver(fillMsg());
    const first = t.last("questions");
    const add = (n: number) => {
      const d = doc.createElement("div");
      d.innerHTML = `<label for="x${n}">Question number ${n}?</label><input id="x${n}" name="x${n}" required>`;
      doc.querySelector("form")!.insertBefore(d, doc.querySelector("button"));
    };
    add(1); await tick(); add(2); await tick();
    expect(t.of("questions")).toHaveLength(1);
    t.deliver({ type: "answers", items: first.items.map((i: any) => ({ key: i.key, value: null })) });
    expect(t.of("questions")).toHaveLength(2);
    expect(t.last("questions").items.map((i: any) => i.label)).toEqual(["Question number 1?", "Question number 2?"]);
    add(3); await tick();
    t.deliver({ type: "answers", items: t.last("questions").items.map((i: any) => ({ key: i.key, value: null })) });
    add(4); await tick();
    expect(t.of("questions")).toHaveLength(2); // üçüncü istek yok
  });
});

describe("gönüllü kimlik (EEO) soruları", () => {
  const EEO = `<form><label for="fn">First name</label><input id="fn" name="fn">
<label for="g">Gender</label><select id="g" name="g"><option value="">Select...</option><option>Male</option><option>Female</option></select>
<label for="v">Veteran Status</label><select id="v" name="v"><option value="">Select...</option><option>I am not a protected veteran</option><option>I identify as a veteran</option></select>
<label for="dis">Disability Status</label><input id="dis" name="dis">
<button type="submit">Submit application</button></form>`;
  it("sorulmaz, tahmin edilmez; yalnız kayıtlı cevap", () => {
    const { t, $ } = setup(EEO);
    t.deliver(fillMsg({ saved_answers: [{ question: "Veteran Status", value: "I am not a protected veteran" }],
      packet: { lang: "en", answers: [{ question: "Gender", answer: "Male" }] } }));
    expect($("#g").value).toBe("");
    expect($("#dis").value).toBe("");
    expect($("#v").selectedIndex).toBe(1);
    expect(t.of("questions")).toHaveLength(0);
    const r = t.last("fill_result");
    expect(r.skipped.filter((x: any) => x.reason === "eeo").map((x: any) => x.label).sort()).toEqual(["Disability Status", "Gender"]);
  });
});
