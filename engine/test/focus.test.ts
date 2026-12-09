import { describe, expect, it, vi } from "vitest";
import { JSDOM } from "jsdom";
import { Engine } from "../src/engine";
import { MemoryTransport } from "../src/transport";
import { fillMsg, settle } from "./helpers";

const HTML = `<form id="f"><label for="fn">First name</label><input id="fn">
<label for="em">Email</label><input id="em" type="email">
<label for="why">Why do you want to work with us?</label><textarea id="why"></textarea>
<button type="submit">Submit application</button></form>`;

function make() {
  const dom = new JSDOM(HTML, { url: "https://example.com/apply", pretendToBeVisual: true });
  const w = dom.window as any;
  const t = new MemoryTransport();
  // Sahte olaylar jsdom'da isTrusted=false: testte tıklamaları kullanıcı dokunuşu say.
  const e = new Engine(w, t, { helloThrottleMs: 0, debounceMs: 0, trusted: () => true });
  e.start();
  return { w, t, e, doc: w.document as Document };
}

describe("odak", () => {
  it("kullanıcı eksik alana dokununca yeniden tarama ve fill_result odağı almaz, blur yok", async () => {
    const c = make();
    c.t.deliver(fillMsg({ packet: { lang: "en", cover_letter: "", answers: [] } }));
    await settle();
    expect(c.t.last("fill_result").missing.map((m: any) => m.label)).toContain("Why do you want to work with us?");
    const why = c.doc.getElementById("why") as HTMLTextAreaElement;
    const blur = vi.spyOn(why, "blur");
    why.dispatchEvent(new c.w.PointerEvent("pointerdown", { bubbles: true }));
    why.focus();
    expect(c.t.of("user_active")).toHaveLength(1);
    const before = c.t.of("fill_result").length;
    why.classList.add("focused"); // sayfanın odak stili: MutationObserver yeniden tarar
    c.doc.getElementById("f")!.insertAdjacentHTML("beforeend", "<p class=hint>Required</p>");
    await settle();
    c.e.refresh(false);
    c.e.releaseFocus();
    // Sunucu cevabı gelse bile kullanıcının alanına yazılmaz.
    c.t.deliver({ type: "answers", items: [{ key: why.getAttribute("data-tph-key"), value: "Cevap" }] });
    await settle();
    expect(c.doc.activeElement).toBe(why);
    expect(blur).not.toHaveBeenCalled();
    expect(why.value).toBe("");
    expect(c.t.of("fill_result").length).toBeGreaterThanOrEqual(before);
  });

  it("motorun odakladığı alan doldurma sonrası bırakılır", async () => {
    const c = make();
    c.t.deliver(fillMsg());
    await settle();
    expect((c.doc.getElementById("em") as HTMLInputElement).value).toBe("deniz.yilmaz@example.com");
    expect(c.doc.activeElement).toBe(c.doc.body);
  });

  it("sayfanın kendi odakladığı alan bırakılmaz", async () => {
    const c = make();
    const why = c.doc.getElementById("why") as HTMLTextAreaElement;
    why.focus();
    c.t.deliver(fillMsg({ packet: { lang: "en", cover_letter: "", answers: [] } }));
    await settle();
    expect(c.doc.activeElement).toBe(why);
  });
});
