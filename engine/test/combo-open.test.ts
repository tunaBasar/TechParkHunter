import { describe, expect, it } from "vitest";
import { JSDOM } from "jsdom";
import { Engine } from "../src/engine";
import { MemoryTransport } from "../src/transport";
import { fillMsg, settle } from "./helpers";

// react-select benzeri sahte liste: odak/mousedown/ArrowDown menüyü açar, Escape'i yok sayar, blur kapatır.
const HTML = `<form id="f"><label for="li">LinkedIn Profile</label><input id="li">
<label for="agr" id="agr-l">Are you subject to any employment agreements?</label>
<div class="select__container"><input id="agr" role="combobox" aria-expanded="false" aria-controls="agr-lb" aria-labelledby="agr-l" aria-required="true"></div>
<div id="agr-lb" role="listbox" hidden><div role="option">Yes</div><div role="option">No</div></div>
<button type="submit">Submit application</button></form>`;

function make() {
  const dom = new JSDOM(HTML, { url: "https://example.com/apply", pretendToBeVisual: true });
  const w = dom.window as any;
  const doc = w.document as Document;
  const inp = doc.getElementById("agr") as HTMLInputElement;
  const lb = doc.getElementById("agr-lb") as HTMLElement;
  let opens = 0;
  const open = () => { opens++; lb.hidden = false; inp.setAttribute("aria-expanded", "true"); };
  const close = () => { lb.hidden = true; inp.setAttribute("aria-expanded", "false"); };
  inp.addEventListener("focus", open);
  inp.addEventListener("mousedown", open);
  inp.addEventListener("keydown", (e: any) => { if (e.key === "ArrowDown") open(); });
  inp.addEventListener("blur", close);
  let submits = 0;
  doc.addEventListener("submit", (e) => { submits++; e.preventDefault(); }, true);
  const t = new MemoryTransport();
  const e = new Engine(w, t, { helloThrottleMs: 0, debounceMs: 0, trusted: (ev: Event) => !!(ev as any).__user || w.__userFocus === true });
  e.start();
  return { w, doc, t, e, inp, lb, opens: () => opens, submits: () => submits };
}

async function drain(e: any) { for (let i = 0; i < 5; i++) { await settle(); await (e.idle || Promise.resolve()); } }

describe("açılır liste bir kez açılır", () => {
  it("motorun açıp seçemediği menü kapanır; kullanıcı başka alana dokunup bırakınca menü yeniden açılmaz", async () => {
    const c = make();
    c.t.deliver(fillMsg({ packet: { lang: "en", cover_letter: "", answers: [] } }));
    await drain(c.e);
    expect(c.opens()).toBeGreaterThanOrEqual(1);
    expect(c.lb.hidden).toBe(true);
    expect(c.inp.getAttribute("aria-expanded")).toBe("false");
    expect(c.doc.activeElement).not.toBe(c.inp);
    const after = c.opens();
    // Kullanıcı LinkedIn alanına dokunur, yazar, bırakır.
    const li = c.doc.getElementById("li") as HTMLInputElement;
    const pd = new c.w.PointerEvent("pointerdown", { bubbles: true }); pd.__user = true;
    li.dispatchEvent(pd);
    c.w.__userFocus = true; li.focus(); c.w.__userFocus = false;
    li.value = "x";
    li.dispatchEvent(new c.w.Event("input", { bubbles: true }));
    c.e.refresh(false);
    await drain(c.e);
    c.w.__userFocus = true; li.blur(); c.w.__userFocus = false;
    c.e.refresh(false);
    await drain(c.e);
    // Sunucu cevabı (soru sorulmadan) gelse de denenmiş liste yeniden açılmaz.
    c.t.deliver({ type: "answers", items: [{ key: c.inp.getAttribute("data-tph-key") || "x", value: "" }] });
    await drain(c.e);
    expect(c.opens()).toBe(after);
    expect(c.lb.hidden).toBe(true);
    expect(c.doc.activeElement).not.toBe(c.inp);
    expect(c.submits()).toBe(0);
  });
});
